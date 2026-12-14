"""Health endpoints: liveness always ok; readiness reports 503 when dependencies are down."""

from httpx import ASGITransport, AsyncClient

from app.main_api import create_app


async def test_healthz_ok() -> None:
    app = create_app()
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
            r = await c.get("/healthz")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


async def test_readyz_reports_unavailable_dependencies() -> None:
    # Test settings point at port 1, where nothing listens.
    app = create_app()
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
            r = await c.get("/readyz")
    assert r.status_code == 503
    body = r.json()
    assert body["status"] == "not_ready"
    assert body["checks"]["postgres"].startswith("error")
    assert body["checks"]["redis"].startswith("error")
