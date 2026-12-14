"""WebSocket gateway process entrypoint: `uvicorn app.main_realtime:app`.

Serves /ws (one-time ticket auth, Redis fan-out on u:{employee_id}).
"""

from fastapi import FastAPI

from app.core.health import router as health_router
from app.core.lifespan import lifespan
from app.realtime.gateway import router as ws_router


def create_app() -> FastAPI:
    app = FastAPI(
        title="Enterprise Connect Realtime",
        version="0.1.0",
        lifespan=lifespan,
        docs_url=None,
        openapi_url=None,
    )
    app.include_router(health_router)
    app.include_router(ws_router)
    return app


app = create_app()
