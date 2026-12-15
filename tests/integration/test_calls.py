import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select, update

from app.core.config import get_settings
from app.core.db import make_engine, make_sessionmaker
from app.integrations.push.apns import PushResult
from app.modules.calls.models import Call
from app.modules.calls.service import expire_ringing
from app.modules.devices.models import Device
from app.outbox.models import OutboxEvent
from app.outbox.relay import relay_once
from tests.integration.conftest import login


@pytest.fixture
async def db():
    engine = make_engine(str(get_settings().database_url))
    yield make_sessionmaker(engine)
    await engine.dispose()


async def _pair(client: AsyncClient, make_user):
    a, b = await make_user("Asha"), await make_user("Bala")
    ha, hb = await login(client, a.email), await login(client, b.email)
    conv = (
        await client.post(
            "/api/v1/conversations/direct", json={"employee_id": str(b.id)}, headers=ha
        )
    ).json()
    return a, b, ha, hb, conv["id"]


async def _register(client, headers, platform="ios", token=None) -> dict[str, str]:
    body: dict[str, Any] = {"platform": platform, "push_token": token or uuid.uuid4().hex * 2}
    if platform == "ios":
        body["apns_env"] = "sandbox"
    r = await client.post("/api/v1/devices", json=body, headers=headers)
    assert r.status_code == 200, r.text
    d = r.json()
    return {"Authorization": f"Device {d['device_id']}.{d['device_secret']}"}


async def test_device_registration_validates_platform_fields(client, make_user) -> None:
    a = await make_user("Asha")
    ha = await login(client, a.email)
    r = await client.post(
        "/api/v1/devices", json={"platform": "ios", "push_token": "x" * 64}, headers=ha
    )
    assert r.status_code == 422
    r = await client.post(
        "/api/v1/devices",
        json={"platform": "android", "push_token": "x" * 64, "apns_env": "sandbox"},
        headers=ha,
    )
    assert r.status_code == 422


async def test_reregistering_a_token_rotates_the_device_secret(client, make_user) -> None:
    a, b, ha, hb, _ = await _pair(client, make_user)
    old = await _register(client, ha, "android", token="t" * 40)
    new = await _register(client, hb, "android", token="t" * 40)  # B signs in on A's phone
    assert old["Authorization"].split(".")[0] == new["Authorization"].split(".")[0]
    r = await client.get(f"/api/v1/calls/{uuid.uuid4()}", headers=old)
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "AUTH_INVALID_DEVICE"


async def test_full_call_flow_with_device_credential(client, make_user, db) -> None:
    a, b, ha, hb, conv_id = await _pair(client, make_user)
    b_device = await _register(client, hb, "ios")

    r = await client.post("/api/v1/calls", json={"conversation_id": conv_id}, headers=ha)
    assert r.status_code == 201, r.text
    call = r.json()["call"]
    assert call["state"] == "ringing" and call["callee_id"] == str(b.id)
    caller_lk = r.json()["livekit"]
    assert caller_lk["room"] == f"call-{call['id']}"

    # The invite event carries the push target for the relay.
    async with db() as s:
        ev = (
            await s.execute(select(OutboxEvent).where(OutboxEvent.event_type == "call.invite"))
        ).scalar_one()
    assert ev.payload["push"] == {"employee_id": str(b.id), "caller_name": "Asha"}

    # The native plugin, with only the device credential, reads state and accepts.
    r = await client.get(f"/api/v1/calls/{call['id']}", headers=b_device)
    assert r.json()["call"]["state"] == "ringing"
    r = await client.post(f"/api/v1/calls/{call['id']}/accept", headers=b_device)
    assert r.status_code == 200, r.text
    assert r.json()["call"]["state"] == "active"
    assert r.json()["livekit"]["room"] == caller_lk["room"]

    r = await client.post(f"/api/v1/calls/{call['id']}/hangup", headers=ha)
    assert r.json()["call"]["state"] == "ended"
    assert r.json()["call"]["end_reason"] == "completed"
    r = await client.post(f"/api/v1/calls/{call['id']}/hangup", headers=b_device)
    assert r.status_code == 200  # already ended: idempotent


async def test_only_the_right_party_can_act(client, make_user) -> None:
    a, b, ha, hb, conv_id = await _pair(client, make_user)
    c = await make_user("Chitra")
    hc = await login(client, c.email)
    call = (
        await client.post("/api/v1/calls", json={"conversation_id": conv_id}, headers=ha)
    ).json()["call"]
    assert (await client.post(f"/api/v1/calls/{call['id']}/accept", headers=ha)).status_code == 403
    assert (await client.post(f"/api/v1/calls/{call['id']}/cancel", headers=hb)).status_code == 403
    assert (await client.get(f"/api/v1/calls/{call['id']}", headers=hc)).status_code == 404


async def test_decline_and_cancel(client, make_user) -> None:
    a, b, ha, hb, conv_id = await _pair(client, make_user)
    call = (
        await client.post("/api/v1/calls", json={"conversation_id": conv_id}, headers=ha)
    ).json()["call"]
    r = await client.post(f"/api/v1/calls/{call['id']}/decline", headers=hb)
    assert r.json()["call"]["end_reason"] == "declined"
    r = await client.post(f"/api/v1/calls/{call['id']}/accept", headers=hb)
    assert r.status_code == 409

    call = (
        await client.post("/api/v1/calls", json={"conversation_id": conv_id}, headers=ha)
    ).json()["call"]
    r = await client.post(f"/api/v1/calls/{call['id']}/cancel", headers=ha)
    assert r.json()["call"]["end_reason"] == "cancelled"


async def test_busy_callee_gets_409(client, make_user) -> None:
    a, b, ha, hb, conv_id = await _pair(client, make_user)
    c = await make_user("Chitra")
    hc = await login(client, c.email)
    conv_cb = (
        await client.post(
            "/api/v1/conversations/direct", json={"employee_id": str(b.id)}, headers=hc
        )
    ).json()["id"]
    assert (
        await client.post("/api/v1/calls", json={"conversation_id": conv_id}, headers=ha)
    ).status_code == 201
    r = await client.post("/api/v1/calls", json={"conversation_id": conv_cb}, headers=hc)
    assert r.status_code == 409 and r.json()["error"]["code"] == "CALLEE_BUSY"


async def test_racing_accept_and_cancel_have_one_winner(client, make_user) -> None:
    a, b, ha, hb, conv_id = await _pair(client, make_user)
    for _ in range(5):
        call = (
            await client.post("/api/v1/calls", json={"conversation_id": conv_id}, headers=ha)
        ).json()["call"]
        acc, can = await asyncio.gather(
            client.post(f"/api/v1/calls/{call['id']}/accept", headers=hb),
            client.post(f"/api/v1/calls/{call['id']}/cancel", headers=ha),
        )
        final = (await client.get(f"/api/v1/calls/{call['id']}", headers=ha)).json()["call"]
        if acc.status_code == 200:
            assert final["state"] == "active" and can.status_code == 409
            await client.post(f"/api/v1/calls/{call['id']}/hangup", headers=ha)
        else:
            assert final["end_reason"] == "cancelled" and acc.status_code == 409


async def test_unanswered_call_expires_as_no_answer(client, make_user, db) -> None:
    a, b, ha, hb, conv_id = await _pair(client, make_user)
    call = (
        await client.post("/api/v1/calls", json={"conversation_id": conv_id}, headers=ha)
    ).json()["call"]
    async with db() as s:
        await s.execute(
            update(Call)
            .where(Call.id == uuid.UUID(call["id"]))
            .values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
        )
        await s.commit()
        assert await expire_ringing(s) == 1
    final = (await client.get(f"/api/v1/calls/{call['id']}", headers=hb)).json()["call"]
    assert (final["state"], final["end_reason"]) == ("ended", "no_answer")
    assert (await client.post(f"/api/v1/calls/{call['id']}/accept", headers=hb)).status_code == 409


class RecordingPush:
    """Stands in for APNs/FCM in this test; the real clients are tested in unit tests."""

    def __init__(self) -> None:
        self.sent: list[tuple[uuid.UUID, dict[str, Any], str]] = []

    async def send_call_invite(self, session, *, employee_id, call, caller_name):
        self.sent.append((employee_id, call, caller_name))
        return [PushResult(True, 200)]


async def test_relay_sends_push_only_for_invites(client, make_user, db) -> None:
    a, b, ha, hb, conv_id = await _pair(client, make_user)
    call = (
        await client.post("/api/v1/calls", json={"conversation_id": conv_id}, headers=ha)
    ).json()["call"]
    await client.post(f"/api/v1/calls/{call['id']}/decline", headers=hb)
    push = RecordingPush()
    redis = client._transport.app.state.redis  # type: ignore[attr-defined]
    assert await relay_once(db, redis, push) == 2
    assert [(e, c["id"], n) for e, c, n in push.sent] == [(b.id, call["id"], "Asha")]


async def test_dispatcher_removes_rejected_tokens(client, make_user, db) -> None:
    import httpx
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    from app.integrations.push.apns import ApnsClient
    from app.integrations.push.dispatcher import PushDispatcher

    a, b, ha, hb, conv_id = await _pair(client, make_user)
    await _register(client, hb, "ios", token="dead" * 16)
    pem = (
        ec.generate_private_key(ec.SECP256R1())
        .private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
        .decode()
    )
    apns = ApnsClient(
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
    call = (
        await client.post("/api/v1/calls", json={"conversation_id": conv_id}, headers=ha)
    ).json()["call"]
    async with db() as s:
        res = await PushDispatcher(apns, None).send_call_invite(
            s, employee_id=b.id, call=call, caller_name="Asha"
        )
        assert res[0].token_invalid
        assert (await s.execute(select(Device).where(Device.employee_id == b.id))).first() is None


async def test_employee_lookup(client, make_user) -> None:
    a, b = await make_user("Asha"), await make_user("Bala")
    ha = await login(client, a.email)
    r = await client.get("/api/v1/employees/lookup", params={"email": b.email.upper()}, headers=ha)
    assert r.json() == {"id": str(b.id), "display_name": "Bala"}
    r = await client.get("/api/v1/employees/lookup", params={"email": "no@x.com"}, headers=ha)
    assert r.status_code == 404
