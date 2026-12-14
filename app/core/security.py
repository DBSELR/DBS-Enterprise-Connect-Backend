"""Password hashing (Argon2id) and access tokens (EdDSA / Ed25519 JWT)."""

import uuid
from datetime import UTC, datetime, timedelta
from functools import lru_cache

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import load_pem_private_key

from app.core.config import get_settings

_hasher = PasswordHasher()

# Verified against when the email is unknown, so login takes the same time either way.
_DUMMY_HASH = _hasher.hash("not-a-real-password")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerificationError, InvalidHashError):
        return False


@lru_cache
def _keys() -> tuple[Ed25519PrivateKey, Ed25519PublicKey]:
    pem = get_settings().jwt_private_key.get_secret_value().encode()
    key = load_pem_private_key(pem, password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("EC_JWT_PRIVATE_KEY must be an Ed25519 private key")
    return key, key.public_key()


def create_access_token(employee_id: uuid.UUID) -> tuple[str, int]:
    s = get_settings()
    now = datetime.now(UTC)
    claims = {
        "sub": str(employee_id),
        "iss": s.jwt_issuer,
        "iat": now,
        "exp": now + timedelta(seconds=s.access_token_ttl_seconds),
        "jti": uuid.uuid4().hex,
        "typ": "access",
    }
    return jwt.encode(claims, _keys()[0], algorithm="EdDSA"), s.access_token_ttl_seconds


class InvalidTokenError(Exception):
    pass


def decode_access_token(token: str) -> uuid.UUID:
    s = get_settings()
    try:
        claims = jwt.decode(
            token,
            _keys()[1],
            algorithms=["EdDSA"],
            issuer=s.jwt_issuer,
            options={"require": ["exp", "iat", "sub", "iss"]},
        )
    except jwt.PyJWTError as exc:
        raise InvalidTokenError(str(exc)) from exc
    if claims.get("typ") != "access":
        raise InvalidTokenError("wrong token type")
    return uuid.UUID(claims["sub"])
