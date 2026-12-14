"""Health endpoints: liveness always ok; readiness reports 503 when dependencies are down."""

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import get_settings
from app.main_api import create_app


async def test_healthz_ok() -> None:
    app = create_app()
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
            r = await c.get("/healthz")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


async def test_readyz_reports_unavailable_dependencies(monkeypatch: pytest.MonkeyPatch) -> None:
    # Port 1: nothing listens there.
    monkeypatch.setenv("EC_DATABASE_URL", "postgresql+asyncpg://ec:ec@127.0.0.1:1/ec_test")
    monkeypatch.setenv("EC_REDIS_URL", "redis://127.0.0.1:1/0")
    get_settings.cache_clear()
    try:
        app = create_app()
        async with app.router.lifespan_context(app):
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
                r = await c.get("/readyz")
    finally:
        get_settings.cache_clear()
    assert r.status_code == 503
    body = r.json()
    assert body["status"] == "not_ready"
    assert body["checks"]["postgres"].startswith("error")
    assert body["checks"]["redis"].startswith("error")
