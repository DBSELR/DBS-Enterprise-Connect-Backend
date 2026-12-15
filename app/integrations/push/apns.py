"""APNs VoIP pushes over HTTP/2 with a token-based (.p8) provider key.

Rules followed (SDD ADR-15, Phase 0 plan): push type `voip`, topic `<bundle id>.voip`,
priority 10, `apns-expiration: 0` so a push that cannot be delivered now is dropped
rather than ringing late. VoIP pushes are sent only for live call invites.
"""

import time
from dataclasses import dataclass
from typing import Any

import httpx
import jwt

PRODUCTION = "https://api.push.apple.com"
SANDBOX = "https://api.sandbox.push.apple.com"


@dataclass
class PushResult:
    ok: bool
    status: int
    reason: str | None = None
    token_invalid: bool = False  # the device token should be deleted


class ApnsClient:
    def __init__(
        self,
        *,
        key_p8: str,
        key_id: str,
        team_id: str,
        bundle_id: str,
        http: httpx.AsyncClient | None = None,
    ) -> None:
        self._key, self._key_id, self._team_id = key_p8, key_id, team_id
        self.topic = f"{bundle_id}.voip"
        self._http = http or httpx.AsyncClient(http2=True, timeout=10)
        self._jwt: tuple[str, float] | None = None

    def provider_token(self) -> str:
        # Apple accepts a provider token for up to 60 minutes; refresh at 50.
        now = time.time()
        if self._jwt is None or now - self._jwt[1] > 50 * 60:
            token = jwt.encode(
                {"iss": self._team_id, "iat": int(now)},
                self._key,
                algorithm="ES256",
                headers={"kid": self._key_id},
            )
            self._jwt = (token, now)
        return self._jwt[0]

    async def send_voip(
        self, device_token: str, payload: dict[str, Any], *, sandbox: bool
    ) -> PushResult:
        base = SANDBOX if sandbox else PRODUCTION
        r = await self._http.post(
            f"{base}/3/device/{device_token}",
            json=payload,
            headers={
                "authorization": f"bearer {self.provider_token()}",
                "apns-topic": self.topic,
                "apns-push-type": "voip",
                "apns-priority": "10",
                "apns-expiration": "0",
            },
        )
        if r.status_code == 200:
            return PushResult(True, 200)
        reason = None
        try:
            reason = r.json().get("reason")
        except ValueError:
            pass
        invalid = r.status_code == 410 or reason in (
            "BadDeviceToken",
            "Unregistered",
            "DeviceTokenNotForTopic",
        )
        return PushResult(False, r.status_code, reason, invalid)

    async def aclose(self) -> None:
        await self._http.aclose()
