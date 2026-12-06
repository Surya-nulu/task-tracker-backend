from fastapi import Request
from redis.asyncio import Redis

from app.core.config import get_settings

# Pub/Sub channel the worker publishes alarm events to (Phase 12).
ALARM_CHANNEL = "alarm_events"


def create_redis() -> Redis:
    """One client per process; it owns a connection pool. Connects lazily on first command."""
    return Redis.from_url(
        get_settings().REDIS_URL,
        decode_responses=True,
        socket_connect_timeout=2,
        # No socket_timeout: Phase 12's Pub/Sub listener blocks on reads indefinitely by design.
        # The periodic PING detects dead idle connections instead.
        health_check_interval=30,
    )


def get_redis(request: Request) -> Redis:
    return request.app.state.redis