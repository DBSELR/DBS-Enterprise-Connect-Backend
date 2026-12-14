import os

# Test settings: no real secrets. Unit tests never connect to these addresses.
os.environ.setdefault("EC_ENV", "test")
os.environ.setdefault("EC_DATABASE_URL", "postgresql+asyncpg://ec:ec@127.0.0.1:1/ec_test")
os.environ.setdefault("EC_REDIS_URL", "redis://127.0.0.1:1/0")
