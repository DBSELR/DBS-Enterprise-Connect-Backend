"""REST API process entrypoint: `uvicorn app.main_api:app`.

Routers are mounted under /api/v1. Task 10 PoC: auth (login, ws-ticket), direct
conversations, messages, and LiveKit call tokens.
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_settings
from app.core.health import router as health_router
from app.core.lifespan import lifespan
from app.modules.auth.router import router as auth_router
from app.modules.calls.router import router as calls_router
from app.modules.conversations.router import router as conversations_router
from app.modules.devices.router import router as devices_router
from app.modules.employees.router import router as employees_router
from app.shared.errors import install_error_handler


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="Enterprise Connect API",
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/api/docs" if settings.env != "prod" else None,
        openapi_url="/api/openapi.json",
    )
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )
    install_error_handler(app)
    app.include_router(health_router)
    app.include_router(auth_router)
    app.include_router(conversations_router)
    app.include_router(calls_router)
    app.include_router(devices_router)
    app.include_router(employees_router)
    return app


app = create_app()
