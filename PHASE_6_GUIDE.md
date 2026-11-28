# Phase 6 — Swagger / API testing (implementation guide)

Everything needed to build Phase 6 yourself. Derived from `plan.md` lines 554–583, adapted to this
repo (UUID ids, the Phase 2 error envelope, Phase 5's alarm routes, Windows PowerShell, Cursor).

**Goal:** make the OpenAPI docs complete enough to drive the whole app from Swagger, walk the
11-step flow there for two users, and freeze the flow in a replayable `.http` collection.

**Prerequisites:** Phase 5 committed and green, Postgres running (`docker start task_tracker_db`),
`alembic current` = `d9a1c4ea1a97 (head)`. Every command runs from `c:\task-tracker-backend\backend`
with the venv active unless stated.

---

## 0. Starting state and what changes

No new endpoints, no behaviour changes, no database changes. Only the OpenAPI output changes,
plus a new regression file.

| Path | Action |
|---|---|
| `app/schemas/common.py` | **modify** — add `error_response()`, `UNAUTHORIZED`, `VALIDATION_ERROR` |
| `app/schemas/task.py` | **modify** — examples on `TaskUpdate`; future `due_at` example |
| `app/schemas/alarm.py` | **modify** — move `trigger_at` examples to 2030 |
| `app/routers/auth.py` | **replace** — shared error docs + docstrings |
| `app/routers/tasks.py` | **replace** — shared error docs, docstrings, `X-Total-Count` header, PUT examples |
| `app/routers/alarms.py` | **replace** — shared error docs, two distinct 409s, docstrings |
| `app/main.py` | **replace** — API description, tag order, Swagger options, version `0.6.0` |
| `docs/api.http` | **create** — full regression flow (REST Client) |
| `app/routers/health.py` | **no change** — already has a summary and a documented 500 |
| `requirements.txt`, `.env`, `.env.example`, Alembic | **no change** |

### What the polish adds (and why)

| Before | After |
|---|---|
| 401/404/409 show the generic `{"detail":"Task not found","code":"not_found"}` example | Each code shows its **real** body, e.g. 401 → `Not authenticated` / `unauthorized` |
| Ack and reschedule share one vague 409 | Two 409s with their actual messages |
| Swagger "Try it out" for alarms uses `2026-12-01…` (rejected as past after Dec 1) | `2030-…` examples that keep working |
| PUT task offers one body | Dropdown: *rename* / *reschedule* / *reopen* |
| `X-Total-Count` undocumented | Listed as a response header on `GET /api/tasks` |
| No API description; tags start with `health` | "How to authorize" text on top; tags ordered auth → tasks → alarms → health |
| Token lost on page reload | `persistAuthorization` keeps it (dev only) |

### Deviations from `plan.md`

- **`.http` file, not a Postman collection.** It's plain text, diffs cleanly in PRs, and runs inside
  Cursor. Postman users can import `http://localhost:8000/openapi.json` instead (section 9.7).
- **Request ids and tokens chain automatically** in the `.http` file (`# @name` request variables),
  and emails get a timestamp, so the file replays without editing or 409s.
- **No `{"due_at": null}` Swagger example.** FastAPI strips `null` from OpenAPI examples, so it would
  render as `{}`. The PUT docstring explains `null` instead.

---

## 1. Packages, `requirements.txt`, `.env`

**No Python packages and no settings.** Confirm the environment:

```powershell
cd c:\task-tracker-backend\backend
.\.venv\Scripts\Activate.ps1
python -m pip check
docker start task_tracker_db
python -m alembic current      # d9a1c4ea1a97 (head)
```

(Use `python -m pip`, not `pip.exe` — your machine's application-control policy blocks `pip.exe`.)

`.env` / `.env.example` stay exactly as they are. The one value Phase 6 relies on:

```dotenv
ENVIRONMENT=development   # production hides /docs, /redoc and /openapi.json
```

**Editor extension (for `docs/api.http`):** install **REST Client** by Huachao Mao
(`humao.rest-client`) from Cursor's Extensions panel (`Ctrl+Shift+X` → search "REST Client").
If the `cursor` CLI is on your PATH: `cursor --install-extension humao.rest-client`.

---

## 2. Alembic

None. Confirm nothing drifted:

```powershell
python -m alembic check        # No new upgrade operations detected.
```

---

## 3. `app/schemas/common.py` — replace the whole file

Keeps everything that's there and adds reusable OpenAPI `responses=` entries.

```python
from datetime import timezone
from typing import Annotated, Any, Dict, List, Optional

from pydantic import AfterValidator, AwareDatetime, BaseModel, Field


class ErrorResponse(BaseModel):
    """Envelope used by every non-2xx response in this API."""

    detail: str = Field(..., examples=["Task not found"])
    code: str = Field(..., examples=["not_found"])


class ValidationErrorResponse(ErrorResponse):
    """422 adds FastAPI's structured error list."""

    errors: Optional[List[Any]] = None


# Rejects naive datetimes with a 422 and converts every accepted value to UTC,
# so the API stores and echoes UTC regardless of the offset the client sent.
UtcDatetime = Annotated[AwareDatetime, AfterValidator(lambda v: v.astimezone(timezone.utc))]


def error_response(description: str, detail: str, code: str) -> Dict[str, Any]:
    """One `responses=` entry: the shared error schema plus a realistic example body."""
    return {
        "model": ErrorResponse,
        "description": description,
        "content": {"application/json": {"example": {"detail": detail, "code": code}}},
    }


UNAUTHORIZED = {
    401: error_response("Missing, invalid or expired token", "Not authenticated", "unauthorized")
}

VALIDATION_ERROR = {
    422: {
        "model": ValidationErrorResponse,
        "description": "Body, path or query parameters failed validation",
        "content": {
            "application/json": {
                "example": {
                    "detail": "Validation error",
                    "code": "validation_error",
                    "errors": [
                        {"type": "missing", "loc": ["body", "title"], "msg": "Field required", "input": {}}
                    ],
                }
            }
        },
    }
}
```

FastAPI merges `model` (the schema) with `content.example` (the sample body), so Swagger shows both.

---

## 4. `app/schemas/task.py` — two edits

**a.** In `TaskCreate`, use a future date for the example:

```python
    due_at: Optional[UtcDatetime] = Field(None, examples=["2030-01-02T22:30:00+05:30"])
```

**b.** Replace the four fields of `TaskUpdate` (keep its `model_config` and `model_validator`):

```python
    title: Optional[str] = Field(None, min_length=1, max_length=200, examples=["Final project report"])
    description: Optional[str] = Field(None, max_length=2000, examples=["Include Q3 numbers"])
    due_at: Optional[UtcDatetime] = Field(None, examples=["2030-01-05T09:00:00+05:30"])
    status: Optional[TaskStatus] = Field(None, examples=["completed"])
```

`Field(None, ...)` keeps every field optional, so `PUT` stays a partial update.

---

## 5. `app/schemas/alarm.py` — one edit

Move both examples past "now" for good (the 60 s past-time rule rejects stale examples):

```python
class AlarmCreate(BaseModel):
    # task_id comes from the path, never the body; extra="forbid" makes it a 422.
    model_config = ConfigDict(extra="forbid")

    trigger_at: FutureUtcDatetime = Field(..., examples=["2030-01-01T09:00:00+05:30"])


class AlarmUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    trigger_at: FutureUtcDatetime = Field(..., examples=["2030-01-01T09:30:00+05:30"])
```

---

## 6. Routers — replace three files

Docstrings become the operation description in Swagger (Markdown allowed). Summaries stay short.

### 6.1 `app/routers/auth.py`

```python
from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import create_access_token
from app.dependencies.auth import CurrentUser
from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse, UserRead
from app.schemas.common import UNAUTHORIZED, VALIDATION_ERROR, error_response
from app.services import auth_service

settings = get_settings()

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(
    "/register",
    response_model=UserRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create an account",
    responses={
        409: error_response("Email already registered", "Email already registered", "conflict"),
        **VALIDATION_ERROR,
    },
)
async def register(body: RegisterRequest, db: AsyncSession = Depends(get_db)) -> UserRead:
    """Emails are stored lowercased. Passwords are 8–64 characters (at most 72 bytes in UTF-8)."""
    user = await auth_service.register(db, body.email, body.password)
    return UserRead.model_validate(user)


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Exchange credentials for an access token",
    responses={
        401: error_response("Wrong email or password", "Invalid email or password", "unauthorized"),
        **VALIDATION_ERROR,
    },
)
async def login(body: LoginRequest, db: AsyncSession = Depends(get_db)) -> TokenResponse:
    """Copy `access_token`, click **Authorize** at the top of this page, and paste it."""
    user = await auth_service.authenticate(db, body.email, body.password)
    return TokenResponse(
        access_token=create_access_token(user.id),
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )


@router.get(
    "/me",
    response_model=UserRead,
    summary="The currently authenticated user",
    responses=UNAUTHORIZED,
)
async def me(user: CurrentUser) -> UserRead:
    """A quick way to check that a token is still valid."""
    return UserRead.model_validate(user)
```

### 6.2 `app/routers/tasks.py`

```python
import uuid
from typing import Annotated, List, Optional

from fastapi import APIRouter, Body, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.dependencies.auth import CurrentUser
from app.schemas.common import UNAUTHORIZED, VALIDATION_ERROR, error_response
from app.schemas.task import TaskCreate, TaskRead, TaskStatus, TaskUpdate
from app.services import task_service

router = APIRouter(
    prefix="/tasks",
    tags=["tasks"],
    responses={**UNAUTHORIZED, **VALIDATION_ERROR},
)

NOT_FOUND = {404: error_response("Task not found (or not yours)", "Task not found", "not_found")}

TOTAL_COUNT_HEADER = {
    200: {
        "headers": {
            "X-Total-Count": {
                "description": "Matching tasks before limit/offset are applied",
                "schema": {"type": "integer"},
            }
        }
    }
}

# Shown as a dropdown in Swagger's "Try it out" for PUT. FastAPI strips null values from
# OpenAPI examples, so a {"due_at": null} example would render as {}.
UPDATE_EXAMPLES = {
    "rename": {"summary": "Change only the title", "value": {"title": "Final project report"}},
    "reschedule": {
        "summary": "Move the due date",
        "value": {"due_at": "2030-01-05T09:00:00+05:30"},
    },
    "reopen": {"summary": "Set back to pending", "value": {"status": "pending"}},
}


@router.post("", response_model=TaskRead, status_code=status.HTTP_201_CREATED, summary="Create a task")
async def create_task(
    body: TaskCreate, user: CurrentUser, db: AsyncSession = Depends(get_db)
) -> TaskRead:
    """New tasks start as `pending`. `due_at` is optional, must include a timezone, and is
    returned in UTC."""
    task = await task_service.create_task(db, user.id, body)
    return TaskRead.model_validate(task)


@router.get(
    "",
    response_model=List[TaskRead],
    summary="List your tasks, newest first",
    responses=TOTAL_COUNT_HEADER,
)
async def list_tasks(
    response: Response,
    user: CurrentUser,
    db: AsyncSession = Depends(get_db),
    # Named status_filter so it doesn't shadow fastapi.status; still ?status= on the wire.
    status_filter: Optional[TaskStatus] = Query(None, alias="status"),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> List[TaskRead]:
    """Filter with `status`, page with `limit` / `offset`. The `X-Total-Count` header holds the
    total number of matching tasks."""
    tasks, total = await task_service.list_tasks(
        db, user.id, status=status_filter, limit=limit, offset=offset
    )
    response.headers["X-Total-Count"] = str(total)
    return [TaskRead.model_validate(task) for task in tasks]


@router.get("/{task_id}", response_model=TaskRead, summary="Get one task", responses=NOT_FOUND)
async def get_task(
    task_id: uuid.UUID, user: CurrentUser, db: AsyncSession = Depends(get_db)
) -> TaskRead:
    """Returns the task with its alarms embedded."""
    task = await task_service.get_task(db, user.id, task_id)
    return TaskRead.model_validate(task)


@router.put(
    "/{task_id}",
    response_model=TaskRead,
    summary="Update a task (only the fields you send change)",
    responses=NOT_FOUND,
)
async def update_task(
    task_id: uuid.UUID,
    body: Annotated[TaskUpdate, Body(openapi_examples=UPDATE_EXAMPLES)],
    user: CurrentUser,
    db: AsyncSession = Depends(get_db),
) -> TaskRead:
    """Partial update. `null` clears `due_at` or `description`; `null` for `title` or `status`
    is a 422."""
    task = await task_service.update_task(db, user.id, task_id, body)
    return TaskRead.model_validate(task)


@router.patch(
    "/{task_id}/complete",
    response_model=TaskRead,
    summary="Mark a task completed",
    responses=NOT_FOUND,
)
async def complete_task(
    task_id: uuid.UUID, user: CurrentUser, db: AsyncSession = Depends(get_db)
) -> TaskRead:
    """Alarms on a completed task don't fire. `PUT {"status": "pending"}` re-enables them."""
    task = await task_service.complete_task(db, user.id, task_id)
    return TaskRead.model_validate(task)


@router.delete(
    "/{task_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Delete a task and its alarms",
    responses=NOT_FOUND,
)
async def delete_task(
    task_id: uuid.UUID, user: CurrentUser, db: AsyncSession = Depends(get_db)
) -> Response:
    """Permanent. The task's alarms are deleted with it."""
    await task_service.delete_task(db, user.id, task_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
```

### 6.3 `app/routers/alarms.py`

`422` moves from the router to each route that has a body or path parameter, so
`GET /alarms/missed` (no inputs) no longer advertises a 422 it can't return.

```python
import uuid
from typing import List

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.dependencies.auth import CurrentUser
from app.schemas.alarm import AlarmCreate, AlarmRead, AlarmUpdate, MissedAlarm
from app.schemas.common import UNAUTHORIZED, VALIDATION_ERROR, error_response
from app.services import alarm_service

router = APIRouter(tags=["alarms"], responses=UNAUTHORIZED)

TASK_NOT_FOUND = {404: error_response("Task not found (or not yours)", "Task not found", "not_found")}
ALARM_NOT_FOUND = {
    404: error_response("Alarm not found (or not yours)", "Alarm not found", "not_found")
}
ALREADY_TRIGGERED = {
    409: error_response(
        "The alarm already fired and can't be rescheduled",
        "Alarm has already been triggered",
        "conflict",
    )
}
NOT_TRIGGERED = {
    409: error_response(
        "The alarm hasn't fired yet, so there is nothing to acknowledge",
        "Alarm has not been triggered yet",
        "conflict",
    )
}


@router.post(
    "/tasks/{task_id}/alarms",
    response_model=AlarmRead,
    status_code=status.HTTP_201_CREATED,
    summary="Add an alarm to a task",
    responses={**TASK_NOT_FOUND, **VALIDATION_ERROR},
)
async def create_alarm(
    task_id: uuid.UUID, body: AlarmCreate, user: CurrentUser, db: AsyncSession = Depends(get_db)
) -> AlarmRead:
    """`trigger_at` must include a timezone and be in the future (60 s grace). The task comes
    from the path; sending `task_id` in the body is a 422."""
    alarm = await alarm_service.create_alarm(db, user.id, task_id, body)
    return AlarmRead.model_validate(alarm)


@router.get(
    "/tasks/{task_id}/alarms",
    response_model=List[AlarmRead],
    summary="List a task's alarms, soonest first",
    responses={**TASK_NOT_FOUND, **VALIDATION_ERROR},
)
async def list_alarms(
    task_id: uuid.UUID, user: CurrentUser, db: AsyncSession = Depends(get_db)
) -> List[AlarmRead]:
    """Includes alarms that already fired; check `is_triggered`."""
    alarms = await alarm_service.list_alarms(db, user.id, task_id)
    return [AlarmRead.model_validate(alarm) for alarm in alarms]


# Declared before the /alarms/{alarm_id} routes so "missed" is never parsed as an alarm id.
@router.get(
    "/alarms/missed",
    response_model=List[MissedAlarm],
    summary="Triggered, unacknowledged alarms on pending tasks",
)
async def list_missed(user: CurrentUser, db: AsyncSession = Depends(get_db)) -> List[MissedAlarm]:
    """Newest first, at most 50. Clients call this after (re)connecting to catch alarms that
    fired while they were offline."""
    return await alarm_service.list_missed(db, user.id)


@router.put(
    "/alarms/{alarm_id}",
    response_model=AlarmRead,
    summary="Reschedule an alarm that hasn't fired yet",
    responses={**ALARM_NOT_FOUND, **ALREADY_TRIGGERED, **VALIDATION_ERROR},
)
async def update_alarm(
    alarm_id: uuid.UUID, body: AlarmUpdate, user: CurrentUser, db: AsyncSession = Depends(get_db)
) -> AlarmRead:
    """The new `trigger_at` follows the same rules as on create."""
    alarm = await alarm_service.update_alarm(db, user.id, alarm_id, body)
    return AlarmRead.model_validate(alarm)


@router.delete(
    "/alarms/{alarm_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Delete an alarm",
    responses={**ALARM_NOT_FOUND, **VALIDATION_ERROR},
)
async def delete_alarm(
    alarm_id: uuid.UUID, user: CurrentUser, db: AsyncSession = Depends(get_db)
) -> Response:
    """Works whether or not the alarm has fired."""
    await alarm_service.delete_alarm(db, user.id, alarm_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/alarms/{alarm_id}/ack",
    response_model=AlarmRead,
    summary="Acknowledge a triggered alarm (clears it from /alarms/missed)",
    responses={**ALARM_NOT_FOUND, **NOT_TRIGGERED, **VALIDATION_ERROR},
)
async def acknowledge_alarm(
    alarm_id: uuid.UUID, user: CurrentUser, db: AsyncSession = Depends(get_db)
) -> AlarmRead:
    """Repeating it is harmless and keeps the first `acknowledged_at`."""
    alarm = await alarm_service.acknowledge_alarm(db, user.id, alarm_id)
    return AlarmRead.model_validate(alarm)
```

---

## 7. `app/main.py` — replace the whole file

Changes: `DESCRIPTION`, tags reordered (and the stale comment removed), `swagger_ui_parameters`,
version `0.6.0`. Lifespan, CORS, handlers and routers are unchanged.

```python
import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_settings
from app.core.database import engine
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
    log.info("startup complete (environment=%s)", settings.ENVIRONMENT)
    yield  # Phase 12 starts the Redis subscriber task here.
    log.info("shutting down")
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
```

---

## 8. `docs/api.http` — create

Create the folder and file at `c:\task-tracker-backend\backend\docs\api.http`:

```powershell
New-Item -ItemType Directory -Force docs | Out-Null
New-Item -ItemType File docs\api.http
```

Paste:

```http
# Task & Alarm API: full regression flow (Phase 6).
# Needs the REST Client extension (humao.rest-client). Click "Send Request" above each
# request, top to bottom: later requests read tokens and ids from earlier responses.
# Emails carry a timestamp, so the whole file can be replayed without 409s.

@baseUrl = http://localhost:8000/api
@password = password123

### 0. Health -> 200
GET {{baseUrl}}/health


### 1. Register user A -> 201
# @name registerA
POST {{baseUrl}}/auth/register
Content-Type: application/json

{
  "email": "a-{{$timestamp}}@x.com",
  "password": "{{password}}"
}


### 2. Login user A -> 200 (steps 3-4 of the Swagger flow happen automatically here)
# @name loginA
POST {{baseUrl}}/auth/login
Content-Type: application/json

{
  "email": "{{registerA.response.body.$.email}}",
  "password": "{{password}}"
}


### 2a. Who am I -> 200
GET {{baseUrl}}/auth/me
Authorization: Bearer {{loginA.response.body.$.access_token}}


### 2b. No token -> 401
GET {{baseUrl}}/tasks


### 5. Create task -> 201
# @name task
POST {{baseUrl}}/tasks
Content-Type: application/json
Authorization: Bearer {{loginA.response.body.$.access_token}}

{
  "title": "Complete project report",
  "due_at": "2030-01-02T22:30:00+05:30"
}


### 6. List tasks -> 200, header X-Total-Count
GET {{baseUrl}}/tasks?limit=10
Authorization: Bearer {{loginA.response.body.$.access_token}}


### 7. Update task (partial) -> 200, only title changes
PUT {{baseUrl}}/tasks/{{task.response.body.$.id}}
Content-Type: application/json
Authorization: Bearer {{loginA.response.body.$.access_token}}

{
  "title": "Final project report"
}


### 8. Create alarm one hour from now -> 201
# @name alarm
POST {{baseUrl}}/tasks/{{task.response.body.$.id}}/alarms
Content-Type: application/json
Authorization: Bearer {{loginA.response.body.$.access_token}}

{
  "trigger_at": "{{$datetime iso8601 1 h}}"
}


### 8a. Alarm in the past -> 422
POST {{baseUrl}}/tasks/{{task.response.body.$.id}}/alarms
Content-Type: application/json
Authorization: Bearer {{loginA.response.body.$.access_token}}

{
  "trigger_at": "2020-01-01T00:00:00Z"
}


### 9. List alarms -> 200, one alarm
GET {{baseUrl}}/tasks/{{task.response.body.$.id}}/alarms
Authorization: Bearer {{loginA.response.body.$.access_token}}


### 9a. Task embeds its alarm -> 200
GET {{baseUrl}}/tasks/{{task.response.body.$.id}}
Authorization: Bearer {{loginA.response.body.$.access_token}}


### 9b. Reschedule alarm -> 200
PUT {{baseUrl}}/alarms/{{alarm.response.body.$.id}}
Content-Type: application/json
Authorization: Bearer {{loginA.response.body.$.access_token}}

{
  "trigger_at": "{{$datetime iso8601 2 h}}"
}


### 9c. Ack an alarm that hasn't fired -> 409
POST {{baseUrl}}/alarms/{{alarm.response.body.$.id}}/ack
Authorization: Bearer {{loginA.response.body.$.access_token}}


### 9d. Missed alarms -> 200, []
GET {{baseUrl}}/alarms/missed
Authorization: Bearer {{loginA.response.body.$.access_token}}


### 10. Complete task -> 200, status "completed"
PATCH {{baseUrl}}/tasks/{{task.response.body.$.id}}/complete
Authorization: Bearer {{loginA.response.body.$.access_token}}


### B1. Register user B -> 201
# @name registerB
POST {{baseUrl}}/auth/register
Content-Type: application/json

{
  "email": "b-{{$timestamp}}@x.com",
  "password": "{{password}}"
}


### B2. Login user B -> 200
# @name loginB
POST {{baseUrl}}/auth/login
Content-Type: application/json

{
  "email": "{{registerB.response.body.$.email}}",
  "password": "{{password}}"
}


### B3. B's task list -> 200, [] and X-Total-Count: 0
GET {{baseUrl}}/tasks
Authorization: Bearer {{loginB.response.body.$.access_token}}


### B4. B reads A's task -> 404
GET {{baseUrl}}/tasks/{{task.response.body.$.id}}
Authorization: Bearer {{loginB.response.body.$.access_token}}


### B5. B updates A's task -> 404
PUT {{baseUrl}}/tasks/{{task.response.body.$.id}}
Content-Type: application/json
Authorization: Bearer {{loginB.response.body.$.access_token}}

{
  "title": "hijacked"
}


### B6. B adds an alarm to A's task -> 404
POST {{baseUrl}}/tasks/{{task.response.body.$.id}}/alarms
Content-Type: application/json
Authorization: Bearer {{loginB.response.body.$.access_token}}

{
  "trigger_at": "{{$datetime iso8601 1 h}}"
}


### B7. B deletes A's alarm -> 404
DELETE {{baseUrl}}/alarms/{{alarm.response.body.$.id}}
Authorization: Bearer {{loginB.response.body.$.access_token}}


### B8. B deletes A's task -> 404
DELETE {{baseUrl}}/tasks/{{task.response.body.$.id}}
Authorization: Bearer {{loginB.response.body.$.access_token}}


### 11. A deletes the task -> 204
DELETE {{baseUrl}}/tasks/{{task.response.body.$.id}}
Authorization: Bearer {{loginA.response.body.$.access_token}}


### 11a. Task is gone -> 404
GET {{baseUrl}}/tasks/{{task.response.body.$.id}}
Authorization: Bearer {{loginA.response.body.$.access_token}}


### 11b. Its alarm went with it -> 404
DELETE {{baseUrl}}/alarms/{{alarm.response.body.$.id}}
Authorization: Bearer {{loginA.response.body.$.access_token}}
```

How it chains: `# @name task` names a request; later requests read its response with
`{{task.response.body.$.id}}`. `{{$datetime iso8601 1 h}}` is "now + 1 hour" in UTC (`…Z`), and
`{{$timestamp}}` makes each run's emails unique. A named request must have been sent at least once
in the current session before anything references it.

---

## 9. Run and verify

### 9.1 Start the app

```powershell
cd c:\task-tracker-backend\backend
.\.venv\Scripts\Activate.ps1
uvicorn app.main:app --reload --port 8000
```

Expect `Application startup complete.`. Run the remaining commands in a **second** window from
`backend\`.

### 9.2 OpenAPI: tags, security scheme, documented codes

The plan's `curl … | python -m json.tool | head -50` in PowerShell form:

```powershell
curl.exe -s http://localhost:8000/openapi.json | python -m json.tool | Select-Object -First 50
```

Then the structured check:

```powershell
$spec = Invoke-RestMethod http://localhost:8000/openapi.json
$spec.info.version
$spec.tags.name
$spec.components.securitySchemes.HTTPBearer
$spec.paths.PSObject.Properties | ForEach-Object {
    $path = $_.Name
    $_.Value.PSObject.Properties | ForEach-Object {
        [pscustomobject]@{
            Method  = $_.Name.ToUpper()
            Path    = $path
            Auth    = [bool]$_.Value.security
            Codes   = ($_.Value.responses.PSObject.Properties.Name | Sort-Object) -join ','
            Summary = $_.Value.summary
        }
    }
} | Format-Table -AutoSize
```

Expected:

```text
0.6.0
auth
tasks
alarms
health

type description                                            scheme
---- -----------                                            ------
http Paste the access_token returned by POST /api/auth/login bearer

Method Path                          Auth  Codes               Summary
------ ----                          ----  -----               -------
GET    /api/health                   False 200,500             Liveness and database check
POST   /api/auth/register            False 201,409,422         Create an account
POST   /api/auth/login               False 200,401,422         Exchange credentials for an access token
GET    /api/auth/me                  True  200,401             The currently authenticated user
POST   /api/tasks                    True  201,401,422         Create a task
GET    /api/tasks                    True  200,401,422         List your tasks, newest first
GET    /api/tasks/{task_id}          True  200,401,404,422     Get one task
PUT    /api/tasks/{task_id}          True  200,401,404,422     Update a task (only the fields you send change)
DELETE /api/tasks/{task_id}          True  204,401,404,422     Delete a task and its alarms
PATCH  /api/tasks/{task_id}/complete True  200,401,404,422     Mark a task completed
POST   /api/tasks/{task_id}/alarms   True  201,401,404,422     Add an alarm to a task
GET    /api/tasks/{task_id}/alarms   True  200,401,404,422     List a task's alarms, soonest first
GET    /api/alarms/missed            True  200,401             Triggered, unacknowledged alarms on pending tasks
PUT    /api/alarms/{alarm_id}        True  200,401,404,409,422 Reschedule an alarm that hasn't fired yet
DELETE /api/alarms/{alarm_id}        True  204,401,404,422     Delete an alarm
POST   /api/alarms/{alarm_id}/ack    True  200,401,404,409,422 Acknowledge a triggered alarm (clears it from /alarms/missed)
```

Every secured route has `Auth = True` and lists 401. Spot-check the examples:

```powershell
$spec.paths.'/api/tasks/{task_id}'.put.requestBody.content.'application/json'.examples.PSObject.Properties.Name
$spec.paths.'/api/tasks'.post.responses.'401'.content.'application/json'.example
$spec.paths.'/api/alarms/{alarm_id}/ack'.post.responses.'409'.content.'application/json'.example
$spec.paths.'/api/alarms/{alarm_id}'.put.responses.'409'.content.'application/json'.example
$spec.paths.'/api/tasks'.get.responses.'200'.headers.'X-Total-Count'.description
```

Expected, in order: `rename reschedule reopen`; `Not authenticated / unauthorized`;
`Alarm has not been triggered yet / conflict`; `Alarm has already been triggered / conflict`;
`Matching tasks before limit/offset are applied`.

### 9.3 Swagger: the 11-step flow as user A

Open http://127.0.0.1:8000/docs. The page header shows version **0.6.0** and the "Authorize in
Swagger" description; sections run **auth → tasks → alarms → health**.

| # | Swagger action | Expect |
|---|---|---|
| 1 | **POST /api/auth/register** → Try it out → `{"email": "swagger-a@x.com", "password": "password123"}` → Execute | 201 (409 on a rerun is fine) |
| 2 | **POST /api/auth/login** with the same body | 200 |
| 3 | Copy `access_token` from the response (without quotes) | — |
| 4 | **Authorize** (top right) → paste the token only, **no** `Bearer ` prefix → Authorize → Close | Lock icons close |
| 5 | **POST /api/tasks** → keep the example body → Execute → copy `id` | 201, `due_at` ends in `Z` |
| 6 | **GET /api/tasks** | 200; response headers show `x-total-count` |
| 7 | **PUT /api/tasks/{task_id}** → paste id → Examples dropdown → *rename* → Execute | 200, only `title` changed |
| 8 | **POST /api/tasks/{task_id}/alarms** → keep the `2030-…` example → Execute → copy alarm `id` | 201, `trigger_at` `2030-01-01T03:30:00Z` |
| 9 | **GET /api/tasks/{task_id}/alarms** | 200, one alarm |
| 10 | **PATCH /api/tasks/{task_id}/complete** | 200, `status: completed` |
| 11 | **DELETE /api/tasks/{task_id}** | 204; then **GET /api/tasks/{task_id}** → 404 |

Then create one more task as A (**POST /api/tasks**, title `Private to A`) and copy its `id`. Reload
the page: you should still be authorized (`persistAuthorization`).

### 9.4 Swagger: isolation as user B

1. **Authorize** → **Logout** → Close.
2. Register + login `swagger-b@x.com`, then Authorize with B's token.
3. **GET /api/tasks** → 200, `[]`. A's task is not listed.
4. With A's `Private to A` id: **GET /api/tasks/{task_id}**, **PUT** (rename), **DELETE**, and
   **POST /api/tasks/{task_id}/alarms** → each **404** `{"detail":"Task not found","code":"not_found"}`.
5. Repeat steps 5–11 of 9.3 as B on B's own task. All pass.
6. **GET /api/alarms/missed** → 200, `[]`.

Each error response in Swagger matches the example shown under that code in the docs.

### 9.5 Replay `docs/api.http`

Open `backend\docs\api.http` in Cursor. Click **Send Request** above each block, top to bottom. The
response opens in a side panel.

| Request | Status |
|---|---|
| 0 health | 200 |
| 1 register A / 2 login A / 2a me | 201 / 200 / 200 |
| 2b no token | 401 |
| 5 create task | 201 |
| 6 list tasks | 200, `X-Total-Count: 1` |
| 7 update task | 200 |
| 8 create alarm / 8a past alarm | 201 / 422 |
| 9 list alarms / 9a get task / 9b reschedule | 200 / 200 (alarm embedded) / 200 |
| 9c ack untriggered / 9d missed | 409 / 200 `[]` |
| 10 complete | 200 |
| B1 register B / B2 login B / B3 B's list | 201 / 200 / 200 `[]` |
| B4–B8 B touches A's task/alarm | 404 each |
| 11 delete / 11a get / 11b delete alarm | 204 / 404 / 404 |

Send the whole file a second time: every status is identical (fresh emails, fresh ids).

### 9.6 Docs are hidden in production

Stop the dev server (`Ctrl+C`), then:

```powershell
$env:ENVIRONMENT = 'production'
uvicorn app.main:app --port 8001
```

In the second window:

```powershell
curl.exe -s -o NUL -w "%{http_code}`n" http://localhost:8001/docs           # 404
curl.exe -s -o NUL -w "%{http_code}`n" http://localhost:8001/openapi.json   # 404
curl.exe -s http://localhost:8001/api/health                                # {"status":"ok","database":"ok"}
```

Stop it, then **remove the override** and restart dev:

```powershell
Remove-Item Env:ENVIRONMENT
uvicorn app.main:app --reload --port 8000
```

(Environment variables beat `.env` in pydantic-settings, so forgetting `Remove-Item` keeps docs off.)

### 9.7 Optional: Postman

Postman → **Import** → **Link** → `http://localhost:8000/openapi.json`. Every request appears grouped
by tag with the example bodies. Set the collection's **Authorization** to *Bearer Token* with A's
token.

### 9.8 Earlier phases still hold

```powershell
curl.exe -s http://localhost:8000/api/health
python -m alembic check
```

Re-run Phase 5 guide sections 9.3–9.12 if you want a full behavioural regression; nothing in this
phase should change a single status code or body.

### 9.9 Clean up

```powershell
docker exec task_tracker_db psql -U postgres -d task_tracker -c "DELETE FROM users WHERE email LIKE '%@x.com';"
```

---

## 10. Commit

```powershell
cd c:\task-tracker-backend
git add -A
git status --short     # backend/docs/api.http included; .env NOT listed
git commit -m "feat(phase6): OpenAPI polish and .http regression collection"
```

---

## 11. Common errors

| Symptom | Cause / fix |
|---|---|
| Swagger "Failed to fetch" | Server not running / crashed (check the uvicorn window). CORS is not involved: `/docs` is same-origin. |
| Every call 401 `Invalid token` after Authorize | Pasted `Bearer eyJ…`. Swagger adds `Bearer ` itself; paste the token only. |
| 401 `Token has expired` | Tokens last `ACCESS_TOKEN_EXPIRE_MINUTES` (60). Log in again and re-authorize. |
| Alarm example in Swagger → 422 "must be in the future" | Example dates not updated to 2030 (section 5). |
| 401/409 examples all say `Task not found` | Routes still use bare `{"model": ErrorResponse}`; use `error_response(...)`. |
| PUT task has no Examples dropdown | `body` not wrapped in `Annotated[TaskUpdate, Body(openapi_examples=...)]`, or `Body` not imported. |
| `GET /api/alarms/missed` still lists 422 | `VALIDATION_ERROR` left on the alarms router instead of per route. |
| Tags in the wrong order / missing | `OPENAPI_TAGS` order or names differ from the routers' `tags=[...]`. |
| `.http`: `{{task.response.body.$.id}}` sent literally | The named request (`# @name task`) hasn't been sent yet in this session. Send it first. |
| `.http`: register returns 409 | `{{$timestamp}}` removed from the email. |
| `.http`: no "Send Request" links | REST Client extension not installed, or the file isn't saved as `.http`. |
| `/docs` 404 in development | `ENVIRONMENT=production` still set in the shell. `Remove-Item Env:ENVIRONMENT`. |
| `pip.exe` "blocked by Application Control policy" | Use `python -m pip …`. |

---

## 12. Security considerations

- **`/docs`, `/redoc`, `/openapi.json` are dev-only** (`ENVIRONMENT=production` disables them).
  Phase 18 hardens this further.
- **`persistAuthorization` stores the token in the browser's localStorage.** Fine on your dev
  machine; another reason docs must never be exposed in production.
- **Error examples are the real messages**, and they're deliberately generic: `Invalid email or
  password` doesn't say which was wrong; cross-user access documents and returns 404, not 403.
- **`docs/api.http` holds no secrets.** Tokens are captured at run time, and the password is a
  throwaway test value. Never paste a real token into a committed file.

---

## 13. Phase 6 completion checklist

From `plan.md` lines 579–581, plus the checks above.

- [ ] `openapi.json` lists tags `auth`, `tasks`, `alarms`, `health` (in that order) and the `HTTPBearer` scheme
- [ ] Every secured operation shows the lock and documents 401; 404 / 409 / 422 documented where they can occur
- [ ] Error examples show the real messages (`Not authenticated`, `Task not found`, both alarm 409s)
- [ ] Request bodies show working examples (alarm `2030-…`); PUT task offers *rename / reschedule / reopen*
- [ ] `GET /api/tasks` documents the `X-Total-Count` header
- [ ] Every operation (except health) has a description; version `0.6.0`
- [ ] 11-step Swagger flow passes for user A
- [ ] User B gets 404 on A's task for GET / PUT / DELETE / add alarm; B's own 5–11 pass; B's list is empty
- [ ] `docs/api.http` replays top to bottom with the documented statuses, twice in a row
- [ ] `/docs` and `/openapi.json` return 404 with `ENVIRONMENT=production`
- [ ] `alembic check` clean; no behaviour changes vs. Phase 5
- [ ] `docs/api.http` committed; `.env` not in git

**Gate:** do not start Phase 7 until every box is ticked.

---

## 14. What Phase 7 builds on

For context only. Phase 7 scaffolds the Vue 3 frontend; its `src/types/api.ts` mirrors the
schemas you can now read straight off `/docs` (`UserRead`, `TokenResponse`, `TaskRead`,
`TaskStatus`, `AlarmRead`, `MissedAlarm`). The frontend runs on `http://localhost:5173`, which is
already in `CORS_ORIGINS`, and reads `X-Total-Count`, which is already exposed.
