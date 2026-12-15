"""Firebase Cloud Messaging HTTP v1, data-only high-priority messages for calls.

Data-only so the app's FirebaseMessagingService runs and hands the call to Core-Telecom
itself; FCM requires that high-priority messages lead to a visible notification, which
the call notification is. The OAuth access token is obtained with the service account's
JWT-bearer grant.
"""

import json
import time
from typing import Any

import httpx
import jwt

from app.integrations.push.apns import PushResult

SCOPE = "https://www.googleapis.com/auth/firebase.messaging"


class FcmClient:
    def __init__(self, service_account_json: str, http: httpx.AsyncClient | None = None) -> None:
        sa = json.loads(service_account_json)
        self.project_id: str = sa["project_id"]
        self._email: str = sa["client_email"]
        self._key: str = sa["private_key"]
        self._token_uri: str = sa.get("token_uri", "https://oauth2.googleapis.com/token")
        self._http = http or httpx.AsyncClient(timeout=10)
        self._access: tuple[str, float] | None = None

    async def access_token(self) -> str:
        now = time.time()
        if self._access and self._access[1] - now > 60:
            return self._access[0]
        assertion = jwt.encode(
            {
                "iss": self._email,
                "scope": SCOPE,
                "aud": self._token_uri,
                "iat": int(now),
                "exp": int(now) + 3600,
            },
            self._key,
            algorithm="RS256",
        )
        r = await self._http.post(
            self._token_uri,
            data={
                "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                "assertion": assertion,
            },
        )
        r.raise_for_status()
        body = r.json()
        self._access = (body["access_token"], now + int(body.get("expires_in", 3600)))
        return self._access[0]

    async def send_call(
        self, device_token: str, data: dict[str, str], ttl_seconds: int
    ) -> PushResult:
        message = {
            "message": {
                "token": device_token,
                "data": data,
                "android": {"priority": "high", "ttl": f"{ttl_seconds}s"},
            }
        }
        r = await self._http.post(
            f"https://fcm.googleapis.com/v1/projects/{self.project_id}/messages:send",
            json=message,
            headers={"authorization": f"Bearer {await self.access_token()}"},
        )
        if r.status_code == 200:
            return PushResult(True, 200)
        status: Any = None
        try:
            status = r.json().get("error", {}).get("status")
            details = r.json().get("error", {}).get("details", [])
            codes = {d.get("errorCode") for d in details if isinstance(d, dict)}
        except ValueError:
            codes = set()
        invalid = r.status_code == 404 or "UNREGISTERED" in codes
        return PushResult(False, r.status_code, str(status or codes or None), invalid)

    async def aclose(self) -> None:
        await self._http.aclose()
