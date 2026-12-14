"""Test configuration.

Unit tests need no services. Integration tests need live PostgreSQL and Redis
(EC_IT_DATABASE_URL, EC_IT_REDIS_URL) and are skipped otherwise. The LiveKit test
also needs a LiveKit server (EC_IT_LIVEKIT_URL, _API_KEY, _API_SECRET).
"""

import os

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat

# A fresh signing key per test run; never a committed secret.
_TEST_KEY = (
    Ed25519PrivateKey.generate()
    .private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption())
    .decode()
)

os.environ["EC_ENV"] = "test"
os.environ["EC_JWT_PRIVATE_KEY"] = _TEST_KEY
os.environ["EC_DATABASE_URL"] = os.getenv(
    "EC_IT_DATABASE_URL", "postgresql+asyncpg://ec:ec@127.0.0.1:1/ec_test"
)
os.environ["EC_REDIS_URL"] = os.getenv("EC_IT_REDIS_URL", "redis://127.0.0.1:1/0")
os.environ["EC_LIVEKIT_URL"] = os.getenv("EC_IT_LIVEKIT_URL", "ws://127.0.0.1:1")
os.environ["EC_LIVEKIT_API_KEY"] = os.getenv("EC_IT_LIVEKIT_API_KEY", "test-key")
os.environ["EC_LIVEKIT_API_SECRET"] = os.getenv(
    "EC_IT_LIVEKIT_API_SECRET", "test-secret-test-secret-test-secret"
)
