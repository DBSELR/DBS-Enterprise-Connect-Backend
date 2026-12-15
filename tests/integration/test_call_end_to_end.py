"""Call signalling across real processes, plus real audio-room join on LiveKit.

B's WebSocket receives call.invite; B accepts with the device credential (as the
native plugin does from the lock screen); A's WebSocket receives call.accepted; both
join the LiveKit room. Needs EC_IT_LIVEKIT_* for the LiveKit half.
"""

import asyncio
import json
import os

import httpx
import pytest
import websockets
from livekit import rtc

from tests.integration.conftest import PASSWORD
from tests.integration.test_end_to_end import stack  # noqa: F401  (fixture)

pytestmark = pytest.mark.skipif(
    not os.getenv("EC_IT_LIVEKIT_URL"), reason="LiveKit server not configured (EC_IT_LIVEKIT_*)"
)


async def _next(ws, type_: str) -> dict:
    while True:
        frame = json.loads(await asyncio.wait_for(ws.recv(), 5))
        if frame["type"] == type_:
            return frame["data"]


async def test_call_invite_accept_and_both_join_livekit(stack, make_user) -> None:  # noqa: F811
    api, ws_base = stack
    a, b = await make_user("Asha"), await make_user("Bala")
    async with httpx.AsyncClient(base_url=api) as c:

        async def auth(u) -> dict[str, str]:
            r = await c.post("/api/v1/auth/login", json={"email": u.email, "password": PASSWORD})
            return {"Authorization": f"Bearer {r.json()['access_token']}"}

        ha, hb = await auth(a), await auth(b)
        dev = (
            await c.post(
                "/api/v1/devices",
                headers=hb,
                json={"platform": "android", "push_token": "e2e-token-" + "x" * 20},
            )
        ).json()
        hdev = {"Authorization": f"Device {dev['device_id']}.{dev['device_secret']}"}
        conv = (
            await c.post(
                "/api/v1/conversations/direct", json={"employee_id": str(b.id)}, headers=ha
            )
        ).json()

        ta = (await c.post("/api/v1/auth/ws-ticket", headers=ha)).json()["ticket"]
        tb = (await c.post("/api/v1/auth/ws-ticket", headers=hb)).json()["ticket"]
        async with (
            websockets.connect(f"{ws_base}/ws?ticket={ta}") as wsa,
            websockets.connect(f"{ws_base}/ws?ticket={tb}") as wsb,
        ):
            await _next(wsa, "ready")
            await _next(wsb, "ready")

            started = await c.post(
                "/api/v1/calls", json={"conversation_id": conv["id"]}, headers=ha
            )
            assert started.status_code == 201
            call_id = started.json()["call"]["id"]
            invite = await _next(wsb, "call.invite")
            assert invite["id"] == call_id and invite["state"] == "ringing"

            accepted = await c.post(f"/api/v1/calls/{call_id}/accept", headers=hdev)
            assert accepted.status_code == 200
            assert (await _next(wsa, "call.accepted"))["state"] == "active"

            lk_a, lk_b = started.json()["livekit"], accepted.json()["livekit"]
            room_a, room_b = rtc.Room(), rtc.Room()
            try:
                await asyncio.wait_for(room_a.connect(lk_a["url"], lk_a["token"]), 15)
                await asyncio.wait_for(room_b.connect(lk_b["url"], lk_b["token"]), 15)
                for _ in range(50):
                    if str(b.id) in {p.identity for p in room_a.remote_participants.values()}:
                        break
                    await asyncio.sleep(0.1)
                assert room_a.name == room_b.name == f"call-{call_id}"
                assert str(b.id) in {p.identity for p in room_a.remote_participants.values()}
            finally:
                await room_a.disconnect()
                await room_b.disconnect()

            await c.post(f"/api/v1/calls/{call_id}/hangup", headers=ha)
            ended = await _next(wsb, "call.ended")
            assert ended["end_reason"] == "completed"
