import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.core import security
from app.core.security import (
    InvalidTokenError,
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)


def test_password_hash_is_argon2id_and_verifies() -> None:
    h = hash_password("correct horse battery staple")
    assert h.startswith("$argon2id$")
    assert "correct horse" not in h
    assert verify_password(h, "correct horse battery staple")
    assert not verify_password(h, "wrong password")


def test_unknown_user_never_verifies() -> None:
    assert not verify_password(None, "not-a-real-password")
    assert not verify_password(None, "anything")


def test_access_token_round_trip_uses_eddsa() -> None:
    emp = uuid.uuid4()
    token, ttl = create_access_token(emp)
    assert ttl == 900
    assert jwt.get_unverified_header(token)["alg"] == "EdDSA"
    assert decode_access_token(token) == emp


def test_tampered_token_rejected() -> None:
    token, _ = create_access_token(uuid.uuid4())
    head, body, sig = token.split(".")
    bad = f"{head}.{body}.{sig[:-2]}{'AA' if sig[-2:] != 'AA' else 'BB'}"
    with pytest.raises(InvalidTokenError):
        decode_access_token(bad)


def test_expired_token_rejected() -> None:
    priv, _ = security._keys()
    past = datetime.now(UTC) - timedelta(hours=1)
    token = jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "iss": "enterprise-connect",
            "iat": past,
            "exp": past + timedelta(minutes=15),
            "typ": "access",
        },
        priv,
        algorithm="EdDSA",
    )
    with pytest.raises(InvalidTokenError):
        decode_access_token(token)


def test_hs256_token_with_public_key_rejected() -> None:
    # Algorithm-confusion guard: only EdDSA is accepted.
    token = jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "iss": "enterprise-connect",
            "iat": datetime.now(UTC),
            "exp": datetime.now(UTC) + timedelta(minutes=5),
            "typ": "access",
        },
        "some-shared-secret-of-sufficient-length",
        algorithm="HS256",
    )
    with pytest.raises(InvalidTokenError):
        decode_access_token(token)
