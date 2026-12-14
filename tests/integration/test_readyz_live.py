"""Readiness against real PostgreSQL and Redis.

Runs only when EC_IT_DATABASE_URL and EC_IT_REDIS_URL point at live services
(the CI job and the infra dev stack set them); otherwise it is skipped.
"""

import os

import pytest
from httpx import ASGITransport, AsyncClient

pytestmark = pytest.mark.skipif(
    not (os.getenv("EC_IT_DATABASE_URL") and os.getenv("EC_IT_REDIS_URL")),
    reason="live PostgreSQL/Redis not configured",
)


async def test_readyz_ok_with_live_services(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.config import get_settings
    from app.main_api import create_app

    monkeypatch.setenv("EC_DATABASE_URL", os.environ["EC_IT_DATABASE_URL"])
    monkeypatch.setenv("EC_REDIS_URL", os.environ["EC_IT_REDIS_URL"])
    get_settings.cache_clear()
    try:
        app = create_app()
        async with app.router.lifespan_context(app):
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
                r = await c.get("/readyz")
    finally:
        get_settings.cache_clear()
    assert r.status_code == 200
    assert r.json() == {"status": "ready", "checks": {"postgres": "ok", "redis": "ok"}}
