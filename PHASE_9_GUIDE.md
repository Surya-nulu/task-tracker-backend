# Phase 9 — Redis (implementation guide)

Everything needed to build Phase 9 yourself. Derived from `plan.md` lines 660–691, adapted to this
repo (`docker-compose.yml` already runs Postgres + pgAdmin, Python 3.12 venv, Windows PowerShell).

**Goal:** Redis running in Docker, one shared async Redis client owned by FastAPI's `lifespan`, and
`GET /api/health` reporting Postgres **and** Redis.

**Prerequisites:** Phase 8 committed and green. `backend\.venv` on Python 3.12, Postgres up,
`alembic current` = `d9a1c4ea1a97 (head)`. Backend commands run from
`C:\task-tracker-backend\backend`; Docker commands from `C:\task-tracker-backend`.

---

## 0. Starting state and what changes

| Path (under `C:\task-tracker-backend\`) | Action |
|---|---|
| `docker-compose.yml` | **modify**: add a `redis` service |
| `backend/requirements.txt` | **modify**: add `redis==8.2.0` |
| `backend/app/core/redis.py` | **create**: client factory, `get_redis` dependency, `ALARM_CHANNEL` |
| `backend/app/main.py` | **modify**: `lifespan` creates and closes the client |
| `backend/app/routers/health.py` | **replace**: checks DB + Redis, 503 when either fails |
| `backend/app/core/config.py` | **modify**: `REDIS_URL` default → `127.0.0.1` |
| `backend/.env`, `backend/.env.example` | **modify**: `REDIS_URL` → `127.0.0.1` |
| `frontend/src/types/api.ts` | **modify**: `HealthResponse` gains `redis` (types mirror the schemas) |
| Alembic, models, other routers, the rest of the frontend | **no change** |

### How the pieces fit

```text
uvicorn start ─► lifespan ─► app.state.redis = create_redis()   (lazy: no connection yet)
                                   │
GET /api/health ─► get_redis(request) ─► await redis.ping()      ┐  run concurrently,
                └► get_db()          ─► SELECT 1                  ┘  2 s timeout each
                   both ok  → 200 {"status":"ok","database":"ok","redis":"ok"}
                   any fail → 503 {"status":"error", …, "<failed>":"error"}
uvicorn stop  ─► lifespan ─► await redis.aclose(); await engine.dispose()

Phase 10–12 reuse: REDIS_URL (Celery broker), ALARM_CHANNEL (Pub/Sub), app.state.redis (subscriber)
```

### Deviations from `plan.md`

- **Redis is a Compose service, not a separate `docker run`.** It sits next to Postgres, uses the same
  `task_tracker_*` container naming, and Phase 16 builds on the same file.
- **Only `redis` is installed now.** The plan's command also installs `celery[redis]` and
  `psycopg[binary]`; those belong to Phase 10, where they're first used. A dry run confirmed
  `redis==8.2.0` resolves together with `celery==5.7.0` and `psycopg==3.3.9`, so Phase 10 won't
  force a downgrade.
- **No `pip freeze > requirements.txt`.** That would replace your short list of direct pins with
  every transitive package. Add the one line by hand, as in Phases 2–4.
- **`REDIS_URL` uses `127.0.0.1`, not `localhost`.** Redis is published on IPv4 loopback only. On
  Windows, `localhost` can resolve to IPv6 `::1` first, and the failed attempt can eat the 2-second
  connect timeout. This is the same reason the Vite proxy targets `127.0.0.1` in Phase 7.
- **The database check now reports `"error"` with a 503** instead of raising the generic 500
  envelope. One endpoint, one shape, and you can see which dependency is down. Exception details
  stay in the server log.
- **Redis port bound to `127.0.0.1`.** Dev Redis has no password, so it isn't exposed to your LAN.

---

## 1. Packages and `requirements.txt`

```powershell
cd C:\task-tracker-backend\backend
.\.venv\Scripts\Activate.ps1
python --version                       # Python 3.12.x
python -m pip install "redis==8.2.0"
python -c "import redis; print(redis.__version__)"   # 8.2.0
```

Add one line to `backend/requirements.txt`. The full file becomes:

```text
fastapi==0.110.0
uvicorn[standard]==0.28.0
sqlalchemy==2.0.28
asyncpg==0.29.0
alembic==1.13.1
pydantic==2.6.4
pydantic-settings==2.2.1
python-dotenv==1.0.1
email-validator==2.1.1
PyJWT==2.8.0
bcrypt==4.1.3
redis==8.2.0
```

```powershell
python -m pip check                    # No broken requirements found.
```

Use only `redis.asyncio`. Don't install `aioredis`: it's the legacy package that was merged into
`redis` 4.2.

---

## 2. Alembic

**None.** No model changes. `python -m alembic current` stays `d9a1c4ea1a97 (head)`.

---

## 3. `docker-compose.yml` — add the `redis` service

Add this block under `services:`, after `pgadmin` and before the top-level `volumes:`:

```yaml
  redis:
    image: redis:7-alpine
    container_name: task_tracker_redis
    ports:
      # Loopback only: dev Redis has no password.
      - "127.0.0.1:6379:6379"
    healthcheck:
      test: ["CMD", "redis-cli", "ping"]
      interval: 5s
      timeout: 3s
      retries: 10
```

No volume. Redis is only a message broker and Pub/Sub channel here. PostgreSQL holds every piece of
data, so nothing is lost when the container is recreated.

---

## 4. `.env`, `.env.example`, `config.py`

In **both** `backend/.env` and `backend/.env.example`, replace the last two lines:

```dotenv
# Used from Phase 9 onward.
REDIS_URL=redis://localhost:6379/0
```

with:

```dotenv
# Celery broker (Phase 10) and Pub/Sub (Phase 12). 127.0.0.1, not localhost: Redis is published
# on IPv4 loopback only. Inside Docker Compose (Phase 16) the host becomes the service name, redis.
REDIS_URL=redis://127.0.0.1:6379/0
```

In `backend/app/core/config.py`, change the default to match:

```python
    # --- Redis / Celery (consumed from Phase 9) --------------------------
    REDIS_URL: str = "redis://127.0.0.1:6379/0"
    CELERY_BROKER_URL: Optional[str] = None
```

No new variables. `CELERY_BROKER_URL` stays unset and falls back to `REDIS_URL`
(`settings.celery_broker`).

---

## 5. `backend/app/core/redis.py` — create

```python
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
```

`decode_responses=True` returns `str` instead of `bytes`, so Phase 12 can feed messages straight
into Pydantic.

---

## 6. `backend/app/main.py` — modify `lifespan`

Add the import next to the other `app.core` imports:

```python
from app.core.redis import create_redis
```

Replace the `lifespan` function:

```python
@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # Created here, not at import time, so each uvicorn worker process gets its own pool.
    app.state.redis = create_redis()
    log.info("startup complete (environment=%s)", settings.ENVIRONMENT)
    yield  # Phase 12 starts the Redis subscriber task here.
    log.info("shutting down")
    await app.state.redis.aclose()
    await engine.dispose()
```

Nothing else in `main.py` changes. Startup does **not** fail if Redis is down. The client is lazy,
and `/api/health` reports the problem.

---

## 7. `backend/app/routers/health.py` — replace

```python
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
```

The timeout keeps the endpoint answering in about 2 seconds even when a dependency hangs.
`redis-py` retries failed connections on its own, so without the timeout a stopped Redis could hold
the request open far longer.

---

## 8. `frontend/src/types/api.ts` — modify

Replace the `HealthResponse` interface at the bottom:

```ts
export interface HealthResponse {
  status: 'ok' | 'error'
  database: 'ok' | 'error'
  redis: 'ok' | 'error'
}
```

Nothing in the UI calls `healthApi` yet. This only keeps the types in step with the Pydantic
schema, the Phase 7 rule.

---

## 9. Run

```powershell
cd C:\task-tracker-backend
docker compose up -d                   # starts redis; postgres/pgadmin stay as they are
docker compose ps                      # task_tracker_redis … Up … (healthy)  (after ~5 s)

cd backend
.\.venv\Scripts\Activate.ps1
uvicorn app.main:app --reload --port 8000
```

Expected uvicorn log: `startup complete (environment=development)`, and no Redis errors. The client
hasn't connected yet.

Frontend (optional, for 10.6):

```powershell
cd C:\task-tracker-backend\frontend
npm run dev
```

---

## 10. Verification

Run these in a second PowerShell window while uvicorn runs.

### 10.1 Redis container answers

```powershell
docker exec task_tracker_redis redis-cli ping
```

```text
PONG
```

### 10.2 Health: everything up

```powershell
curl.exe -s -w "`nHTTP %{http_code}`n" http://127.0.0.1:8000/api/health
```

```text
{"status":"ok","database":"ok","redis":"ok"}
HTTP 200
```

### 10.3 Health: Redis down → 503

```powershell
cd C:\task-tracker-backend
docker compose stop redis
Measure-Command { curl.exe -s -w "`nHTTP %{http_code}`n" http://127.0.0.1:8000/api/health | Out-Host } | Select-Object TotalSeconds
```

```text
{"status":"error","database":"ok","redis":"error"}
HTTP 503
TotalSeconds : ~2 or less
```

The uvicorn window shows `WARNING … app.routers.health | health check failed: redis` with a
traceback (`ConnectionError` or `TimeoutError`). The REST API keeps working without Redis. Signed
in at http://localhost:5173, the dashboard still loads and saves tasks.

### 10.4 Redis back → ok, without restarting uvicorn

```powershell
docker compose start redis
Start-Sleep -Seconds 3
curl.exe -s -w "`nHTTP %{http_code}`n" http://127.0.0.1:8000/api/health
```

```text
{"status":"ok","database":"ok","redis":"ok"}
HTTP 200
```

The same client reconnects by itself.

### 10.5 Health: Postgres down → 503

```powershell
docker stop task_tracker_db
curl.exe -s -w "`nHTTP %{http_code}`n" http://127.0.0.1:8000/api/health
docker start task_tracker_db
Start-Sleep -Seconds 3
curl.exe -s -w "`nHTTP %{http_code}`n" http://127.0.0.1:8000/api/health
```

```text
{"status":"error","database":"error","redis":"ok"}
HTTP 503
{"status":"ok","database":"ok","redis":"ok"}
HTTP 200
```

### 10.6 Through the Vite proxy

```powershell
curl.exe -s http://localhost:5173/api/health
```

```text
{"status":"ok","database":"ok","redis":"ok"}
```

### 10.7 One shared client (not one per request)

```powershell
1..5 | ForEach-Object { curl.exe -s http://127.0.0.1:8000/api/health | Out-Null }
docker exec task_tracker_redis redis-cli CLIENT LIST
```

Expect **two** lines. One is the backend's pooled connection (`cmd=ping`). The other is the
`redis-cli` you just ran (`cmd=client|list`). Five requests reused one connection. If you see
around five `cmd=ping` lines, the client is being created per request instead of in `lifespan`.

### 10.8 Clean shutdown

Press `Ctrl+C` in the uvicorn window.

```text
INFO     app.main | shutting down
INFO     uvicorn.error | Application shutdown complete.
```

There should be no `Unclosed connection`, `Event loop is closed` or `ResourceWarning` lines.

### 10.9 Swagger

Start uvicorn again, then open http://127.0.0.1:8000/docs. Expand **health → GET /api/health**:
the response schema has `status`, `database`, `redis`, and **503** is documented with the example
body. **Try it out → Execute** → 200 with all three `"ok"`.

### 10.10 Frontend types and backend imports

```powershell
cd C:\task-tracker-backend\frontend
npm run type-check                     # exit 0

cd ..\backend
python -c "from app.core.redis import ALARM_CHANNEL, create_redis; print(ALARM_CHANNEL)"   # alarm_events
python -m alembic check                # No new upgrade operations detected.
```

---

## 11. Commit

```powershell
cd C:\task-tracker-backend
git add docker-compose.yml backend frontend/src/types/api.ts PHASE_9_GUIDE.md
git status --short     # backend/.env must NOT be listed (git-ignored)
git commit -m "feat(phase9): Redis service, shared async client in lifespan, DB+Redis health check"
```

---

## 12. Common errors

| Symptom | Cause / fix |
|---|---|
| `redis: "error"` and log `Error 10061 connecting to 127.0.0.1:6379` | Container not running: `docker compose up -d redis`. |
| Log `Timeout connecting to server` | `REDIS_URL` still says `localhost` and IPv6 `::1` is tried first; use `127.0.0.1`. |
| `ModuleNotFoundError: No module named 'redis'` | Installed outside the venv. Activate `.venv` and reinstall. |
| `AttributeError: 'State' object has no attribute 'redis'` | `lifespan` not updated, or the app was built without `lifespan=lifespan`. |
| `AttributeError: 'Redis' object has no attribute 'aclose'` | Old `redis` package. Check that `redis.__version__` is `8.2.0`. |
| `ImportError` mentioning `aioredis` | Legacy package. `pip uninstall aioredis`; import from `redis.asyncio`. |
| Health takes 20+ seconds when Redis is down | `asyncio.wait_for` missing; redis-py's built-in retries are running uninterrupted. |
| `Bind for 127.0.0.1:6379 failed: port is already allocated` | Another Redis (for example an old `task_redis` from `docker run`) holds the port: `docker ps`, then `docker rm -f <name>`. |
| `docker compose ps` shows `(unhealthy)` | Image still starting, or the healthcheck block is mis-indented. `docker logs task_tracker_redis`. |
| `npm run type-check` fails in `services/api.ts` | `HealthResponse` edited incorrectly. It must keep `status` and `database` and add `redis`. |

---

## 13. Security considerations

- **No Redis password in dev.** That's why the port is bound to `127.0.0.1` only. In production,
  Redis lives on a private network with no host port, and/or `requirepass` is set (Phase 18). The
  password then goes in `REDIS_URL` (`redis://:password@host:6379/0`), never in code.
- **Health responses reveal nothing internal.** Only `ok` / `error`. Hostnames, ports and exception
  text stay in the server log.
- **`/api/health` is unauthenticated on purpose.** Load balancers and Compose healthchecks call it.
  Phase 19 splits it into `/api/health/live` and `/api/health/ready`.
- **Redis is not a source of truth.** Anything published there can be lost. PostgreSQL stays the
  record of every alarm (`plan.md` decision 7).

---

## 14. Phase 9 completion checklist

From `plan.md` lines 690–691, plus the checks above.

- [ ] `task_tracker_redis` runs from `docker-compose.yml` (`redis:7-alpine`, port `127.0.0.1:6379`); `redis-cli ping` → `PONG`; `docker compose ps` → `healthy`
- [ ] `redis==8.2.0` installed in `.venv` and pinned in `requirements.txt`; `pip check` clean
- [ ] `REDIS_URL=redis://127.0.0.1:6379/0` in `.env`, `.env.example` and the `config.py` default
- [ ] `app/core/redis.py` has `create_redis()`, `get_redis()`, `ALARM_CHANNEL = "alarm_events"`
- [ ] One shared client created in `lifespan`, stored on `app.state.redis`, closed on shutdown (`CLIENT LIST` shows one backend connection; clean `Ctrl+C`)
- [ ] `/api/health` → 200 `{"status":"ok","database":"ok","redis":"ok"}`
- [ ] Redis stopped → 503 `redis: "error"` within about 2 s; restarted → 200 without restarting uvicorn
- [ ] Postgres stopped → 503 `database: "error"`; restarted → 200
- [ ] REST API and dashboard keep working while Redis is down
- [ ] Frontend `HealthResponse` has `redis`; `npm run type-check` passes; `alembic check` clean
- [ ] Committed without `.env`

**Next:** Phase 10 adds `celery[redis]` and `psycopg[binary]` and a worker that uses `REDIS_URL` as
its broker.
