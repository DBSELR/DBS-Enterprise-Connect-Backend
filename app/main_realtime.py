"""WebSocket gateway process entrypoint: `uvicorn app.main_realtime:app`.

The /ws endpoint (ticket auth, Redis fan-out on u:{employee_id}) is added in the PoC
(Task 10) and Phase 2. Only health endpoints exist at this stage.
"""

from fastapi import FastAPI

from app.core.health import router as health_router
from app.core.lifespan import lifespan


def create_app() -> FastAPI:
    app = FastAPI(
        title="Enterprise Connect Realtime",
        version="0.1.0",
        lifespan=lifespan,
        docs_url=None,
        openapi_url=None,
    )
    app.include_router(health_router)
    return app


app = create_app()
