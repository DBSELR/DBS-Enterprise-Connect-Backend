"""Request shape of APNs and FCM calls, checked against a local httpx transport."""

import json

import httpx
import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa

from app.integrations.push.apns import ApnsClient
from app.integrations.push.fcm import FcmClient


def _p8() -> tuple[str, ec.EllipticCurvePublicKey]:
    key = ec.generate_private_key(ec.SECP256R1())
    pem = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode()
    return pem, key.public_key()


async def test_apns_voip_request_follows_apple_rules() -> None:
    pem, pub = _p8()
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return httpx.Response(200)

    c = ApnsClient(
        key_p8=pem,
        key_id="KEY123",
        team_id="TEAM456",
        bundle_id="com.ex.app",
        http=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )
    res = await c.send_voip("abc123", {"call_id": "c1"}, sandbox=True)
    assert res.ok
    req = seen[0]
    assert str(req.url) == "https://api.sandbox.push.apple.com/3/device/abc123"
    assert req.headers["apns-topic"] == "com.ex.app.voip"
    assert req.headers["apns-push-type"] == "voip"
    assert req.headers["apns-priority"] == "10"
    assert req.headers["apns-expiration"] == "0"
    token = req.headers["authorization"].removeprefix("bearer ")
    assert jwt.get_unverified_header(token) == {"alg": "ES256", "kid": "KEY123", "typ": "JWT"}
    assert jwt.decode(token, pub, algorithms=["ES256"])["iss"] == "TEAM456"
    assert json.loads(req.content) == {"call_id": "c1"}

    await c.send_voip("abc123", {}, sandbox=False)
    assert seen[1].url.host == "api.push.apple.com"


async def test_apns_unregistered_token_is_flagged_invalid() -> None:
    pem, _ = _p8()
    c = ApnsClient(
        key_p8=pem,
        key_id="K",
        team_id="T",
        bundle_id="b",
        http=httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda r: httpx.Response(410, json={"reason": "Unregistered"})
            )
        ),
    )
    res = await c.send_voip("t", {}, sandbox=False)
    assert (res.ok, res.status, res.reason, res.token_invalid) == (False, 410, "Unregistered", True)


async def test_fcm_gets_oauth_token_then_sends_high_priority_data_message() -> None:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode()
    sa = json.dumps(
        {
            "project_id": "ec-test",
            "client_email": "svc@ec-test.iam.example",
            "private_key": pem,
            "token_uri": "https://oauth2.example/token",
        }
    )
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        if req.url.host == "oauth2.example":
            return httpx.Response(200, json={"access_token": "ya29.test", "expires_in": 3600})
        return httpx.Response(200, json={"name": "projects/ec-test/messages/1"})

    c = FcmClient(sa, http=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    res = await c.send_call("fcm-token", {"type": "call.invite", "call_id": "c1"}, 45)
    assert res.ok
    form = dict(httpx.QueryParams(seen[0].content.decode()))
    assert form["grant_type"] == "urn:ietf:params:oauth:grant-type:jwt-bearer"
    claims = jwt.decode(
        form["assertion"],
        key.public_key(),
        algorithms=["RS256"],
        audience="https://oauth2.example/token",
    )
    assert claims["scope"] == "https://www.googleapis.com/auth/firebase.messaging"
    send = seen[1]
    assert str(send.url) == "https://fcm.googleapis.com/v1/projects/ec-test/messages:send"
    assert send.headers["authorization"] == "Bearer ya29.test"
    body = json.loads(send.content)["message"]
    assert body["token"] == "fcm-token"
    assert body["android"] == {"priority": "high", "ttl": "45s"}
    assert body["data"]["type"] == "call.invite"
    assert "notification" not in body

    await c.send_call("fcm-token", {}, 30)
    assert len(seen) == 3  # access token was cached


async def test_fcm_unregistered_token_is_flagged_invalid() -> None:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode()
    sa = json.dumps({"project_id": "p", "client_email": "e", "private_key": pem})

    def handler(req: httpx.Request) -> httpx.Response:
        if "oauth2" in req.url.host:
            return httpx.Response(200, json={"access_token": "t"})
        return httpx.Response(
            404,
            json={
                "error": {
                    "status": "NOT_FOUND",
                    "details": [
                        {
                            "@type": "type.googleapis.com/google.firebase.fcm.v1.FcmError",
                            "errorCode": "UNREGISTERED",
                        }
                    ],
                }
            },
        )

    c = FcmClient(sa, http=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    res = await c.send_call("gone", {}, 45)
    assert not res.ok and res.token_invalid
