import os
import subprocess
import sys
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.core.config import get_settings
from app.core.db import make_engine, make_sessionmaker
from app.main_api import create_app
from app.modules.employees.service import create_employee

LIVE = bool(os.getenv("EC_IT_DATABASE_URL") and os.getenv("EC_IT_REDIS_URL"))
PASSWORD = "integration-test-password"


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    if LIVE:
        return
    skip = pytest.mark.skip(reason="live PostgreSQL/Redis not configured (EC_IT_*)")
    for item in items:
        if "integration" in str(item.path):
            item.add_marker(skip)


@pytest.fixture(scope="session", autouse=True)
def _migrate() -> None:
    if not LIVE:
        return
    get_settings.cache_clear()
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True)


@pytest.fixture(autouse=True)
async def _clean_db() -> None:
    if not LIVE:
        return
    engine = make_engine(str(get_settings().database_url))
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "TRUNCATE calls, devices, messages, conversation_members, conversations, "
                "outbox_events, employees"
            )
        )
    await engine.dispose()


@dataclass
class User:
    id: uuid.UUID
    email: str
    name: str


@pytest.fixture
async def make_user() -> AsyncIterator[object]:
    engine = make_engine(str(get_settings().database_url))
    factory = make_sessionmaker(engine)

    async def _make(name: str) -> User:
        email = f"{name.lower()}-{uuid.uuid4().hex[:6]}@example.com"
        async with factory() as s:
            emp = await create_employee(s, email=email, display_name=name, password=PASSWORD)
            await s.commit()
            return User(emp.id, email, name)

    yield _make
    await engine.dispose()


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    app = create_app()
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
            yield c


async def login(c: AsyncClient, email: str, password: str = PASSWORD) -> dict[str, str]:
    r = await c.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}
