"""Sends call pushes to every registered phone of an employee."""

import logging
import uuid
from datetime import UTC, datetime
from typing import Any, Protocol

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.integrations.push.apns import ApnsClient, PushResult
from app.integrations.push.fcm import FcmClient
from app.modules.devices.service import devices_for, remove_device

log = logging.getLogger(__name__)


class CallPushSender(Protocol):
    async def send_call_invite(
        self,
        session: AsyncSession,
        *,
        employee_id: uuid.UUID,
        call: dict[str, Any],
        caller_name: str,
    ) -> list[PushResult]: ...


class PushDispatcher:
    def __init__(self, apns: ApnsClient | None, fcm: FcmClient | None) -> None:
        self.apns, self.fcm = apns, fcm

    @classmethod
    def from_settings(cls, s: Settings) -> "PushDispatcher":
        apns = None
        if s.apns_key_p8 and s.apns_key_id and s.apns_team_id and s.apns_bundle_id:
            apns = ApnsClient(
                key_p8=s.apns_key_p8.get_secret_value(),
                key_id=s.apns_key_id,
                team_id=s.apns_team_id,
                bundle_id=s.apns_bundle_id,
            )
        fcm = (
            FcmClient(s.fcm_service_account_json.get_secret_value())
            if s.fcm_service_account_json
            else None
        )
        if apns is None:
            log.warning("APNs not configured: iOS call pushes will not be sent")
        if fcm is None:
            log.warning("FCM not configured: Android call pushes will not be sent")
        return cls(apns, fcm)

    async def send_call_invite(
        self,
        session: AsyncSession,
        *,
        employee_id: uuid.UUID,
        call: dict[str, Any],
        caller_name: str,
    ) -> list[PushResult]:
        expires = datetime.fromisoformat(call["expires_at"])
        ttl = max(1, int((expires - datetime.now(UTC)).total_seconds()))
        data = {
            "type": "call.invite",
            "call_id": call["id"],
            "caller_id": call["caller_id"],
            "caller_name": caller_name,
            "expires_at": call["expires_at"],
        }
        results: list[PushResult] = []
        for dev in await devices_for(session, employee_id):
            if dev.platform == "ios":
                if self.apns is None:
                    results.append(PushResult(False, 0, "apns_not_configured"))
                    continue
                res = await self.apns.send_voip(
                    dev.push_token, data, sandbox=dev.apns_env == "sandbox"
                )
            else:
                if self.fcm is None:
                    results.append(PushResult(False, 0, "fcm_not_configured"))
                    continue
                res = await self.fcm.send_call(dev.push_token, data, ttl)
            if res.token_invalid:
                log.info("removing device %s: push token rejected (%s)", dev.id, res.reason)
                await remove_device(session, dev.id)
            elif not res.ok:
                log.warning("call push to device %s failed: %s %s", dev.id, res.status, res.reason)
            results.append(res)
        return results
