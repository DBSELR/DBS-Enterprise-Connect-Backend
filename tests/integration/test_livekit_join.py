"""LiveKit connectivity: two employees in a DM get tokens from our API and both join
the same LiveKit room on a real LiveKit server, and each sees the other.

Needs EC_IT_LIVEKIT_URL / _API_KEY / _API_SECRET pointing at a running LiveKit server
(locally: `livekit-server --dev`; in staging: the real media server).
"""

import asyncio
import os

import pytest
from httpx import AsyncClient
from livekit import rtc

from tests.integration.conftest import login

pytestmark = pytest.mark.skipif(
    not os.getenv("EC_IT_LIVEKIT_URL"), reason="LiveKit server not configured (EC_IT_LIVEKIT_*)"
)


async def test_two_members_join_the_conversation_room(client: AsyncClient, make_user) -> None:
    a, b = await make_user("Asha"), await make_user("Bala")
    ha, hb = await login(client, a.email), await login(client, b.email)
    conv = (
        await client.post(
            "/api/v1/conversations/direct", json={"employee_id": str(b.id)}, headers=ha
        )
    ).json()

    ta = (await client.post(f"/api/v1/conversations/{conv['id']}/call-token", headers=ha)).json()
    tb = (await client.post(f"/api/v1/conversations/{conv['id']}/call-token", headers=hb)).json()
    assert ta["room"] == tb["room"] == f"conv-{conv['id']}"
    assert "secret" not in ta and ta["expires_in"] == 600

    room_a, room_b = rtc.Room(), rtc.Room()
    seen_by_a = asyncio.Event()

    @room_a.on("participant_connected")
    def _on_join(p: rtc.RemoteParticipant) -> None:
        if p.identity == str(b.id):
            seen_by_a.set()

    try:
        await asyncio.wait_for(room_a.connect(ta["url"], ta["token"]), 15)
        await asyncio.wait_for(room_b.connect(tb["url"], tb["token"]), 15)
        await asyncio.wait_for(seen_by_a.wait(), 10)

        assert room_a.name == room_b.name == ta["room"]
        assert room_a.local_participant.identity == str(a.id)
        assert room_a.local_participant.name == "Asha"
        assert str(a.id) in {p.identity for p in room_b.remote_participants.values()}
    finally:
        await room_a.disconnect()
        await room_b.disconnect()


async def test_forged_token_is_rejected_by_livekit(client: AsyncClient) -> None:
    from livekit import api

    forged = (
        api.AccessToken(os.environ["EC_IT_LIVEKIT_API_KEY"], "wrong-secret-wrong-secret-wrong-1")
        .with_identity("intruder")
        .with_grants(api.VideoGrants(room_join=True, room="conv-anything"))
        .to_jwt()
    )
    room = rtc.Room()
    with pytest.raises(Exception):  # noqa: B017 - SDK raises ConnectError
        await asyncio.wait_for(room.connect(os.environ["EC_IT_LIVEKIT_URL"], forged), 15)
    await room.disconnect()
