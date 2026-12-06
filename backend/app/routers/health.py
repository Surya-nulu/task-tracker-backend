import asyncio
import logging
from typing import Awaitable, Literal

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.redis import get_redis

log = logging.getLogger(__name__)

router = APIRouter(prefix="/health", tags=["health"])

CHECK_TIMEOUT_SECONDS = 2

CheckResult = Literal["ok", "error"]


class HealthResponse(BaseModel):
    status: CheckResult
    database: CheckResult
    redis: CheckResult


async def _check(name: str, probe: Awaitable[object]) -> CheckResult:
    try:
        await asyncio.wait_for(probe, timeout=CHECK_TIMEOUT_SECONDS)
        return "ok"
    except Exception:
        # The traceback stays in the server log; the response never exposes hosts or errors.
        log.warning("health check failed: %s", name, exc_info=True)
        return "error"


@router.get(
    "",
    response_model=HealthResponse,
    summary="Liveness plus database and Redis checks",
    responses={
        503: {
            "model": HealthResponse,
            "description": "At least one dependency is unreachable",
            "content": {
                "application/json": {
                    "example": {"status": "error", "database": "ok", "redis": "error"}
                }
            },
        }
    },
)
async def health(
    response: Response,
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
) -> HealthResponse:
    database, redis_state = await asyncio.gather(
        _check("database", db.execute(text("SELECT 1"))),
        _check("redis", redis.ping()),
    )
    healthy = database == "ok" and redis_state == "ok"
    if not healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return HealthResponse(
        status="ok" if healthy else "error", database=database, redis=redis_state
    )