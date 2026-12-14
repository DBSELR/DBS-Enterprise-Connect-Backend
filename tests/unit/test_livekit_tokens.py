import time
import uuid

import jwt

from app.core.config import get_settings
from app.integrations.livekit.tokens import create_join_token, room_name_for


def test_join_token_is_scoped_to_one_room_and_short_lived() -> None:
    conv, emp = uuid.uuid4(), uuid.uuid4()
    room = room_name_for(conv)
    token = create_join_token(room=room, identity=emp, name="Asha")
    claims = jwt.decode(
        token,
        get_settings().livekit_api_secret.get_secret_value(),
        algorithms=["HS256"],
        options={"verify_aud": False},
    )
    assert claims["iss"] == get_settings().livekit_api_key
    assert claims["sub"] == str(emp)
    assert claims["video"]["room"] == room
    assert claims["video"]["roomJoin"] is True
    assert not claims["video"].get("roomAdmin")
    assert not claims["video"].get("roomCreate")
    assert 590 <= claims["exp"] - time.time() <= 600
