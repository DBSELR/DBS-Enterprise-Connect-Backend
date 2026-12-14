"""LiveKit access tokens. The API secret never leaves the backend (SDD ADR-14)."""

import uuid
from datetime import timedelta

from livekit import api

from app.core.config import get_settings


def room_name_for(conversation_id: uuid.UUID) -> str:
    return f"conv-{conversation_id}"


def create_join_token(*, room: str, identity: uuid.UUID, name: str) -> str:
    s = get_settings()
    grants = api.VideoGrants(
        room_join=True,
        room=room,
        can_publish=True,
        can_subscribe=True,
        can_publish_data=True,
        room_create=False,
        room_admin=False,
    )
    return (
        api.AccessToken(s.livekit_api_key, s.livekit_api_secret.get_secret_value())
        .with_identity(str(identity))
        .with_name(name)
        .with_grants(grants)
        .with_ttl(timedelta(seconds=s.livekit_token_ttl_seconds))
        .to_jwt()
    )
