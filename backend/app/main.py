import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_settings
from app.core.database import engine
from app.core.redis import create_redis
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging
from app.routers import alarms, auth, health, tasks

settings = get_settings()
log = logging.getLogger(__name__)

DESCRIPTION = """
Backend for the Task & Alarm app.

**Authorize in Swagger:** `POST /api/auth/register` → `POST /api/auth/login` → copy
`access_token` → **Authorize** (top right) → paste → **Authorize** → **Close**.

- Datetimes must include a timezone (`Z` or `+05:30`). Responses are always UTC.
- Other users' tasks and alarms return **404**, never 403.
- Every error has the same body: `{"detail": "...", "code": "..."}`.
"""

# Order here is the order of sections in Swagger: the happy path first.
OPENAPI_TAGS = [
    {"name": "auth", "description": "Registration, login and the current user."},
    {"name": "tasks", "description": "Your tasks. Other users' tasks are invisible (404)."},
    {"name": "alarms", "description": "Alarms on your tasks, plus missed-alarm reconciliation."},
    {"name": "health", "description": "Liveness and dependency checks."},
]


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # Created here, not at import time, so each uvicorn worker process gets its own pool.
    app.state.redis = create_redis()
    log.info("startup complete (environment=%s)", settings.ENVIRONMENT)
    yield  # Phase 12 starts the Redis subscriber task here.
    log.info("shutting down")
    await app.state.redis.aclose()
    await engine.dispose()


def create_app() -> FastAPI:
    configure_logging()

    app = FastAPI(
        title="Task & Alarm API",
        version="0.6.0",
        description=DESCRIPTION,
        openapi_tags=OPENAPI_TAGS,
        lifespan=lifespan,
        # persistAuthorization keeps the pasted token across page reloads (stored in the
        # browser's localStorage), which is why /docs must stay dev-only.
        swagger_ui_parameters={"persistAuthorization": True, "displayRequestDuration": True},
        # Swagger is dev-only; Phase 18 hardens this further.
        docs_url=None if settings.is_production else "/docs",
        redoc_url=None if settings.is_production else "/redoc",
        openapi_url=None if settings.is_production else "/openapi.json",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        # Browsers hide non-standard response headers from JS unless exposed.
        expose_headers=["X-Total-Count"],
    )

    register_exception_handlers(app)
    app.include_router(health.router, prefix=settings.API_PREFIX)
    app.include_router(auth.router, prefix=settings.API_PREFIX)
    app.include_router(tasks.router, prefix=settings.API_PREFIX)
    app.include_router(alarms.router, prefix=settings.API_PREFIX)

    return app


app = create_app()