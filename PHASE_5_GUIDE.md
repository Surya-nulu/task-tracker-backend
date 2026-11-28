# Phase 5 — Alarm CRUD (implementation guide)

Everything needed to build Phase 5 yourself. Derived from `plan.md` lines 501–550, adapted to this
repo (UUID primary keys, Phase 4's public `get_owned_task`, Windows PowerShell).

**Goal:** alarms nested under tasks, ownership enforced through the task, plus the two
reconciliation endpoints (`GET /api/alarms/missed`, `POST /api/alarms/{id}/ack`) that later phases
use when the browser was offline while an alarm fired.

**Prerequisites:** Phase 4 committed and green, Postgres running (`docker start task_tracker_db`),
`alembic current` = `aac71b7aca5d (head)`. Every command runs from `c:\task-tracker-backend\backend`
with the venv active unless stated.

---

## 0. Starting state and what changes

| Path | Action |
|---|---|
| `app/models/alarm.py` | **modify** — add `triggered_at`, `acknowledged_at`, partial index `ix_alarms_due` |
| `alembic/versions/xxxx_alarm_tracking.py` | **generate** — 2 columns + index swap |
| `app/schemas/alarm.py` | **modify** — `AlarmCreate`, `AlarmUpdate`, extended `AlarmRead`, `MissedAlarm` |
| `app/services/alarm_service.py` | **create** — all alarm logic, owner-scoped through the task |
| `app/routers/alarms.py` | **create** — the six endpoints |
| `app/main.py` | **modify** — `alarms` tag, router, version `0.5.0` |
| `app/schemas/task.py` | **no change** — already imports `AlarmRead` (done in Phase 4) |
| `app/services/task_service.py` | **no change** — `get_owned_task` is already public |
| `requirements.txt`, `.env`, `.env.example` | **no change** |

### Endpoints (all require Bearer)

| Method | Path | Body → Response | Codes |
|---|---|---|---|
| POST | `/api/tasks/{task_id}/alarms` | `AlarmCreate{trigger_at}` → `AlarmRead` | 201, 401, 404, 422 |
| GET | `/api/tasks/{task_id}/alarms` | → `AlarmRead[]` (soonest first) | 200, 401, 404, 422 |
| GET | `/api/alarms/missed` | → `MissedAlarm[]` (newest trigger first, max 50) | 200, 401 |
| PUT | `/api/alarms/{alarm_id}` | `AlarmUpdate{trigger_at}` → `AlarmRead` | 200, 401, 404, 409, 422 |
| DELETE | `/api/alarms/{alarm_id}` | → empty | 204, 401, 404, 422 |
| POST | `/api/alarms/{alarm_id}/ack` | → `AlarmRead` (sets `acknowledged_at`) | 200, 401, 404, 409, 422 |

```text
AlarmRead   = {id, task_id, trigger_at, is_triggered, triggered_at, acknowledged_at, created_at}
MissedAlarm = {alarm_id, task_id, title, trigger_at, triggered_at}
```

**"Missed"** = `is_triggered AND acknowledged_at IS NULL AND task.status = 'pending'`. The alarm row
*is* the notification record; there is no separate notifications table.

### Deviations from `plan.md` (because of this repo)

- **IDs are UUIDs.** A non-UUID in the path is a **422**; a well-formed UUID that isn't yours is a
  **404**.
- **The old `ix_alarms_trigger_at` index is dropped.** The plan's end-state model has no plain index
  on `trigger_at`; the partial `ix_alarms_due` replaces it for the only query that filters on it
  (the Phase 10 worker). One less index to maintain on every insert.
- **Ack on an untriggered alarm is a 409** (the plan lists only 200/404). Allowing it would stamp
  `acknowledged_at` early, and the alarm would never show up as missed when it actually fires.
- **Ack is idempotent.** Acking twice returns 200 and keeps the first `acknowledged_at`.
- **The past-time check is a reusable `Annotated` type**, not a `field_validator`, so `AlarmCreate`
  and `AlarmUpdate` share it.
- **`PUT` locks the alarm row** (`FOR UPDATE`). The Phase 10 worker claims rows with
  `SKIP LOCKED`, so it can't fire an alarm half-way through an edit.
- **Alarms can be added to completed tasks.** They're suppressed by the worker query and the
  missed query (`status = 'pending'`), and re-opening the task re-enables them — no row mutation.

---

## 1. Packages, `requirements.txt`, `.env`

**Nothing to install and no new settings.** Phase 5 only uses FastAPI, SQLAlchemy and Pydantic,
which are already pinned. `ALARM_BATCH_SIZE` / `ALARM_CHECK_INTERVAL_SECONDS` already exist in
`Settings` with defaults and are first used in Phase 10. Confirm the environment:

```powershell
cd c:\task-tracker-backend\backend
.\.venv\Scripts\Activate.ps1
pip check
docker start task_tracker_db
python -m alembic current      # aac71b7aca5d (head)
```

For reference, `.env` and `.env.example` stay exactly as they are:

```dotenv
DATABASE_URL=postgresql+asyncpg://postgres:<password>@localhost:5432/task_tracker
JWT_SECRET=<secret>
JWT_ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=60
ENVIRONMENT=development
API_PREFIX=/api
CORS_ORIGINS=["http://localhost:5173"]
REDIS_URL=redis://localhost:6379/0
```

---

## 2. `app/models/alarm.py` — replace the whole file

```python
import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Optional

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.task import Task


class Alarm(Base, TimestampMixin):
    __tablename__ = "alarms"
    __table_args__ = (
        # The worker's hot query is "untriggered alarms due now". A partial index
        # holds only untriggered rows, so it stays small as history grows.
        Index("ix_alarms_due", "trigger_at", postgresql_where=text("is_triggered = false")),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    task_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tasks.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    trigger_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    is_triggered: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
    triggered_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    acknowledged_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    task: Mapped["Task"] = relationship("Task", back_populates="alarms")
```

What changed vs. the current file:
- `Optional`, `Index`, `text` imported.
- `index=True` **removed** from `trigger_at` (drops `ix_alarms_trigger_at`).
- `triggered_at`, `acknowledged_at` added (nullable, no default).
- `__table_args__` with the explicitly named partial index.

> Keep `task_id`'s `index=True`. `alarms.task_id` is filtered on by every list query and by the
> FK cascade.

---

## 3. Alembic migration

```powershell
python -m alembic revision --autogenerate -m "alarm tracking"
```

Expected log lines (order may vary):

```text
INFO  [alembic.autogenerate.compare] Detected added column 'alarms.triggered_at'
INFO  [alembic.autogenerate.compare] Detected added column 'alarms.acknowledged_at'
INFO  [alembic.autogenerate.compare] Detected added index 'ix_alarms_due' on '('trigger_at',)'
INFO  [alembic.autogenerate.compare] Detected removed index 'ix_alarms_trigger_at' on 'alarms'
Generating ...\alembic\versions\<rev>_alarm_tracking.py ...  done
```

**Open the generated file and check it.** `down_revision` must be `'aac71b7aca5d'`. The body should be
equivalent to this (quote style and `op.f()` wrappers may differ):

```python
def upgrade() -> None:
    op.add_column("alarms", sa.Column("triggered_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("alarms", sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True))
    op.drop_index("ix_alarms_trigger_at", table_name="alarms")
    op.create_index(
        "ix_alarms_due",
        "alarms",
        ["trigger_at"],
        unique=False,
        postgresql_where=sa.text("is_triggered = false"),
    )


def downgrade() -> None:
    op.drop_index(
        "ix_alarms_due",
        table_name="alarms",
        postgresql_where=sa.text("is_triggered = false"),
    )
    op.create_index("ix_alarms_trigger_at", "alarms", ["trigger_at"], unique=False)
    op.drop_column("alarms", "acknowledged_at")
    op.drop_column("alarms", "triggered_at")
```

**Red flags:**
- `create_index('ix_alarms_due', …)` **without** `postgresql_where` → the model's `Index` is missing
  `postgresql_where=text(...)`. Delete the file, fix the model, regenerate.
- Anything touching `tasks`, `users`, `ck_tasks_status_valid`, or column types → the model edit went
  wrong. Delete the file, fix, regenerate.

Apply, round-trip, and confirm:

```powershell
python -m alembic upgrade head
python -m alembic downgrade -1
python -m alembic upgrade head
python -m alembic current      # <new rev> (head)
python -m alembic check        # No new upgrade operations detected.
docker exec task_tracker_db psql -U postgres -d task_tracker -c "\d alarms"
```

`\d alarms` must show:

```text
 triggered_at    | timestamp with time zone |
 acknowledged_at | timestamp with time zone |
...
Indexes:
    "pk_alarms" PRIMARY KEY, btree (id)
    "ix_alarms_due" btree (trigger_at) WHERE is_triggered = false
    "ix_alarms_task_id" btree (task_id)
```

and **no** `ix_alarms_trigger_at`.

---

## 4. `app/schemas/alarm.py` — replace the whole file

```python
import uuid
from datetime import datetime, timedelta, timezone
from typing import Annotated, Optional

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from app.schemas.common import UtcDatetime

# Tolerates small clock skew between client and server.
PAST_TOLERANCE = timedelta(seconds=60)


def _not_in_past(value: datetime) -> datetime:
    if value < datetime.now(timezone.utc) - PAST_TOLERANCE:
        raise ValueError("trigger_at must be in the future")
    return value


# Aware (naive → 422), converted to UTC, and no more than 60 s in the past.
FutureUtcDatetime = Annotated[UtcDatetime, AfterValidator(_not_in_past)]


class AlarmCreate(BaseModel):
    # task_id comes from the path, never the body; extra="forbid" makes it a 422.
    model_config = ConfigDict(extra="forbid")

    trigger_at: FutureUtcDatetime = Field(..., examples=["2026-12-01T09:00:00+05:30"])


class AlarmUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    trigger_at: FutureUtcDatetime = Field(..., examples=["2026-12-01T09:30:00+05:30"])


class AlarmRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    task_id: uuid.UUID
    trigger_at: datetime
    is_triggered: bool
    triggered_at: Optional[datetime]
    acknowledged_at: Optional[datetime]
    created_at: datetime


class MissedAlarm(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    alarm_id: uuid.UUID
    task_id: uuid.UUID
    title: str
    trigger_at: datetime
    triggered_at: datetime
```

Why these choices:
- `FutureUtcDatetime` builds on Phase 4's `UtcDatetime`: naive → 422 `timezone_aware`, any offset →
  UTC, then the past check runs on the UTC value.
- A past time returns 422 with `"msg": "Value error, trigger_at must be in the future"`.
- `is_triggered`, `triggered_at`, `acknowledged_at` are **not** in the input schemas. Only the
  worker (Phase 10) and `/ack` set them.
- `TaskRead.alarms` is `List[AlarmRead]`, so task responses pick up the two new fields automatically.

---

## 5. `app/services/alarm_service.py` — create

Every function takes `(db, user_id, ...)`. An alarm is only ever loaded through a join to its task
filtered by `Task.user_id`.

```python
import uuid
from datetime import datetime, timezone
from typing import List

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError
from app.models import Alarm, Task
from app.schemas.alarm import AlarmCreate, AlarmUpdate, MissedAlarm
from app.schemas.task import TaskStatus
from app.services.task_service import get_owned_task

MISSED_LIMIT = 50


async def get_owned_alarm(
    db: AsyncSession, user_id: uuid.UUID, alarm_id: uuid.UUID, *, lock: bool = False
) -> Alarm:
    stmt = select(Alarm).join(Task).where(Alarm.id == alarm_id, Task.user_id == user_id)
    if lock:
        # The worker claims due alarms with SKIP LOCKED, so it skips a row being edited.
        stmt = stmt.with_for_update(of=Alarm)
    alarm = await db.scalar(stmt)
    if alarm is None:
        # 404, not 403: never confirm that another user's alarm exists.
        raise NotFoundError("Alarm not found")
    return alarm


async def create_alarm(
    db: AsyncSession, user_id: uuid.UUID, task_id: uuid.UUID, data: AlarmCreate
) -> Alarm:
    task = await get_owned_task(db, user_id, task_id)
    alarm = Alarm(task_id=task.id, trigger_at=data.trigger_at)
    db.add(alarm)
    await db.commit()
    return alarm


async def list_alarms(db: AsyncSession, user_id: uuid.UUID, task_id: uuid.UUID) -> List[Alarm]:
    await get_owned_task(db, user_id, task_id)
    rows = await db.scalars(
        select(Alarm).where(Alarm.task_id == task_id).order_by(Alarm.trigger_at, Alarm.id)
    )
    return list(rows)


async def update_alarm(
    db: AsyncSession, user_id: uuid.UUID, alarm_id: uuid.UUID, data: AlarmUpdate
) -> Alarm:
    alarm = await get_owned_alarm(db, user_id, alarm_id, lock=True)
    if alarm.is_triggered:
        raise ConflictError("Alarm has already been triggered")
    alarm.trigger_at = data.trigger_at
    await db.commit()
    return alarm


async def delete_alarm(db: AsyncSession, user_id: uuid.UUID, alarm_id: uuid.UUID) -> None:
    alarm = await get_owned_alarm(db, user_id, alarm_id)
    await db.delete(alarm)
    await db.commit()


async def acknowledge_alarm(db: AsyncSession, user_id: uuid.UUID, alarm_id: uuid.UUID) -> Alarm:
    alarm = await get_owned_alarm(db, user_id, alarm_id)
    if not alarm.is_triggered:
        raise ConflictError("Alarm has not been triggered yet")
    if alarm.acknowledged_at is None:
        # A Python value, not func.now(): a SQL expression would be expired after
        # flush and need a lazy reload, which async cannot do.
        alarm.acknowledged_at = datetime.now(timezone.utc)
        await db.commit()
    return alarm


async def list_missed(db: AsyncSession, user_id: uuid.UUID) -> List[MissedAlarm]:
    rows = await db.execute(
        select(
            Alarm.id.label("alarm_id"),
            Alarm.task_id,
            Task.title,
            Alarm.trigger_at,
            Alarm.triggered_at,
        )
        .select_from(Alarm)
        .join(Task)
        .where(
            Task.user_id == user_id,
            Task.status == TaskStatus.PENDING.value,
            Alarm.is_triggered.is_(True),
            Alarm.acknowledged_at.is_(None),
        )
        .order_by(Alarm.triggered_at.desc(), Alarm.id.desc())
        .limit(MISSED_LIMIT)
    )
    return [MissedAlarm.model_validate(row) for row in rows]
```

Notes:
- **Ownership:** create/list go through `task_service.get_owned_task` (404 `Task not found`);
  update/delete/ack go through `get_owned_alarm` (404 `Alarm not found`).
- **The ack path and `alarms=[]`:** unlike `create_task`, nothing here serialises `alarm.task`, so
  no relationship is ever lazy-loaded. `AlarmRead` reads only column attributes.
- **New alarms return `triggered_at: null` / `acknowledged_at: null`** without a refresh: the ORM
  inserts explicit NULLs for nullable columns with no default, and `created_at` comes back via
  Phase 1's `eager_defaults=True`.
- **Deleting a triggered alarm is allowed.** It's the user's data.

---

## 6. `app/routers/alarms.py` — create

No router `prefix`: the paths span `/tasks/...` and `/alarms/...`.

```python
import uuid
from typing import List

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.dependencies.auth import CurrentUser
from app.schemas.alarm import AlarmCreate, AlarmRead, AlarmUpdate, MissedAlarm
from app.schemas.common import ErrorResponse, ValidationErrorResponse
from app.services import alarm_service

router = APIRouter(
    tags=["alarms"],
    responses={
        401: {"model": ErrorResponse, "description": "Missing, invalid or expired token"},
        422: {"model": ValidationErrorResponse},
    },
)

TASK_NOT_FOUND = {404: {"model": ErrorResponse, "description": "Task not found (or not yours)"}}
ALARM_NOT_FOUND = {404: {"model": ErrorResponse, "description": "Alarm not found (or not yours)"}}
CONFLICT = {409: {"model": ErrorResponse, "description": "Alarm state does not allow this"}}


@router.post(
    "/tasks/{task_id}/alarms",
    response_model=AlarmRead,
    status_code=status.HTTP_201_CREATED,
    summary="Add an alarm to a task",
    responses=TASK_NOT_FOUND,
)
async def create_alarm(
    task_id: uuid.UUID, body: AlarmCreate, user: CurrentUser, db: AsyncSession = Depends(get_db)
) -> AlarmRead:
    alarm = await alarm_service.create_alarm(db, user.id, task_id, body)
    return AlarmRead.model_validate(alarm)


@router.get(
    "/tasks/{task_id}/alarms",
    response_model=List[AlarmRead],
    summary="List a task's alarms, soonest first",
    responses=TASK_NOT_FOUND,
)
async def list_alarms(
    task_id: uuid.UUID, user: CurrentUser, db: AsyncSession = Depends(get_db)
) -> List[AlarmRead]:
    alarms = await alarm_service.list_alarms(db, user.id, task_id)
    return [AlarmRead.model_validate(alarm) for alarm in alarms]


# Declared before the /alarms/{alarm_id} routes so "missed" is never parsed as an alarm id.
@router.get(
    "/alarms/missed",
    response_model=List[MissedAlarm],
    summary="Triggered, unacknowledged alarms on pending tasks",
)
async def list_missed(user: CurrentUser, db: AsyncSession = Depends(get_db)) -> List[MissedAlarm]:
    return await alarm_service.list_missed(db, user.id)


@router.put(
    "/alarms/{alarm_id}",
    response_model=AlarmRead,
    summary="Reschedule an alarm that hasn't fired yet",
    responses={**ALARM_NOT_FOUND, **CONFLICT},
)
async def update_alarm(
    alarm_id: uuid.UUID, body: AlarmUpdate, user: CurrentUser, db: AsyncSession = Depends(get_db)
) -> AlarmRead:
    alarm = await alarm_service.update_alarm(db, user.id, alarm_id, body)
    return AlarmRead.model_validate(alarm)


@router.delete(
    "/alarms/{alarm_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Delete an alarm",
    responses=ALARM_NOT_FOUND,
)
async def delete_alarm(
    alarm_id: uuid.UUID, user: CurrentUser, db: AsyncSession = Depends(get_db)
) -> Response:
    await alarm_service.delete_alarm(db, user.id, alarm_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/alarms/{alarm_id}/ack",
    response_model=AlarmRead,
    summary="Acknowledge a triggered alarm (clears it from /alarms/missed)",
    responses={**ALARM_NOT_FOUND, **CONFLICT},
)
async def acknowledge_alarm(
    alarm_id: uuid.UUID, user: CurrentUser, db: AsyncSession = Depends(get_db)
) -> AlarmRead:
    alarm = await alarm_service.acknowledge_alarm(db, user.id, alarm_id)
    return AlarmRead.model_validate(alarm)
```

---

## 7. `app/main.py` — three edits

**a.** Import the router:

```python
from app.routers import alarms, auth, health, tasks
```

**b.** Add the tag and drop the stale comment:

```python
OPENAPI_TAGS = [
    {"name": "health", "description": "Liveness and dependency checks."},
    {"name": "auth", "description": "Registration, login and the current user."},
    {"name": "tasks", "description": "Your tasks. Other users' tasks are invisible (404)."},
    {"name": "alarms", "description": "Alarms on your tasks, plus missed-alarm reconciliation."},
]
```

**c.** In `create_app()`: bump the version and include the router (after `tasks`):

```python
        version="0.5.0",
```

```python
    register_exception_handlers(app)
    app.include_router(health.router, prefix=settings.API_PREFIX)
    app.include_router(auth.router, prefix=settings.API_PREFIX)
    app.include_router(tasks.router, prefix=settings.API_PREFIX)
    app.include_router(alarms.router, prefix=settings.API_PREFIX)
```

CORS needs no change.

---

## 8. Run the application

```powershell
cd c:\task-tracker-backend\backend
.\.venv\Scripts\Activate.ps1
uvicorn app.main:app --reload --port 8000
```

Expect `Application startup complete.`. http://127.0.0.1:8000/docs now has an **alarms** section
with six operations, each with a lock icon.

---

## 9. Verification

Use a **second** PowerShell window, from `backend\`. Keep the same window open for all of section 9:
`$A`, `$B`, `$TID`, `$AID` only exist in that session.

### 9.1 Helpers (paste once per window)

Same `Api` / `Get-Token` as Phase 4, plus `Utc` (an ISO UTC time N minutes from now) and `Psql`.

```powershell
function Api {
    param([string]$Method, [string]$Path, [hashtable]$Body, [string]$Token, [switch]$Headers)
    $a = @('-s', '-w', '\nHTTP %{http_code}\n', '-X', $Method, "http://localhost:8000/api$Path")
    if ($Headers) { $a += '-i' }
    if ($Token) { $a += @('-H', "Authorization: Bearer $Token") }
    $tmp = $null
    if ($Body) {
        $tmp = New-TemporaryFile
        $Body | ConvertTo-Json -Compress | Set-Content -Encoding ascii $tmp
        $a += @('-H', 'Content-Type: application/json', '--data-binary', "@$tmp")
    }
    curl.exe @a
    if ($tmp) { Remove-Item $tmp }
}

function Get-Token([string]$Email, [string]$Password = 'password123') {
    $body = @{ email = $Email; password = $Password } | ConvertTo-Json
    try {
        Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/auth/register `
            -ContentType 'application/json' -Body $body | Out-Null
    } catch {}
    (Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/auth/login `
        -ContentType 'application/json' -Body $body).access_token
}

function Utc([int]$Minutes) {
    (Get-Date).ToUniversalTime().AddMinutes($Minutes).ToString("yyyy-MM-dd'T'HH:mm:ss'Z'")
}

function Psql([string]$Sql) {
    docker exec task_tracker_db psql -U postgres -d task_tracker -c $Sql
}

$A = Get-Token 'alice@x.com'
$B = Get-Token 'bob@x.com'
```

Nothing prints. That's expected. `$A` and `$B` should each print a long JWT if you type them.

Patterns used below:
- `($out = Api ...)` prints the response **and** stores it; `($out[0] | ConvertFrom-Json).id` pulls
  the id from the JSON line.
- For lists, assign first, then read a property: `$x = (Api ...)[0] | ConvertFrom-Json; $x.title`.
  (`... | ConvertFrom-Json | Select-Object title` shows blank columns in Windows PowerShell 5.1.)

### 9.2 Create a task to hang alarms on

```powershell
($out = Api POST /tasks @{ title = 'Alarm demo' } -Token $A)
$TID = ($out[0] | ConvertFrom-Json).id
$TID
```
`HTTP 201` and a UUID.

### 9.3 Create alarms → 201, `trigger_at` converted to UTC

```powershell
($out = Api POST "/tasks/$TID/alarms" @{ trigger_at = '2030-01-01T09:00:00+05:30' } -Token $A)
$AID = ($out[0] | ConvertFrom-Json).id
($out = Api POST "/tasks/$TID/alarms" @{ trigger_at = (Utc 60) } -Token $A)
$AID2 = ($out[0] | ConvertFrom-Json).id
$AID; $AID2
```
```text
{"id":"…","task_id":"<TID>","trigger_at":"2030-01-01T03:30:00Z","is_triggered":false,"triggered_at":null,"acknowledged_at":null,"created_at":"…Z"}
HTTP 201
```
`09:00 +05:30` came back as `03:30Z`. The second alarm is one hour from now.

### 9.4 Create validation → 422

```powershell
Api POST "/tasks/$TID/alarms" @{ trigger_at = (Utc -5) } -Token $A
Api POST "/tasks/$TID/alarms" @{ trigger_at = '2030-01-01T09:00:00' } -Token $A
Api POST "/tasks/$TID/alarms" @{ } -Token $A
Api POST "/tasks/$TID/alarms" @{ trigger_at = (Utc 60); task_id = $TID } -Token $A
Api POST "/tasks/$TID/alarms" @{ trigger_at = (Utc 60); is_triggered = $true } -Token $A
```
Each is `"code":"validation_error"` with `HTTP 422`:
1. `"msg":"Value error, trigger_at must be in the future"` (5 min in the past).
2. `"type":"timezone_aware"` (naive datetime).
3. `"type":"missing"` on `trigger_at` (body is `{}`).
4. `"type":"extra_forbidden"` on `task_id`.
5. `"type":"extra_forbidden"` on `is_triggered`.

### 9.5 Task lookups → 404 / 422 / 401

```powershell
Api POST /tasks/00000000-0000-0000-0000-000000000000/alarms @{ trigger_at = (Utc 60) } -Token $A   # 404 Task not found
Api GET  /tasks/00000000-0000-0000-0000-000000000000/alarms -Token $A                              # 404 Task not found
Api GET  /tasks/1/alarms -Token $A                                                                 # 422 (not a UUID)
Api GET  "/tasks/$TID/alarms"                                                                      # 401
Api GET  /alarms/missed                                                                            # 401
```

### 9.6 List → soonest first; tasks embed alarms

```powershell
$alarms = (Api GET "/tasks/$TID/alarms" -Token $A)[0] | ConvertFrom-Json
$alarms | Format-Table id, trigger_at, is_triggered
$task = (Api GET "/tasks/$TID" -Token $A)[0] | ConvertFrom-Json
$task.alarms | Format-Table id, trigger_at, triggered_at, acknowledged_at
```
Two alarms: the "one hour from now" one first, then `2030-01-01T03:30:00Z`. The task response embeds
the same two, with `triggered_at` and `acknowledged_at` empty (null). No `MissingGreenlet` in the
server log.

### 9.7 Update → 200 / 422 / 404

```powershell
Api PUT "/alarms/$AID" @{ trigger_at = '2030-01-01T10:00:00Z' } -Token $A              # 200, trigger_at 10:00Z
Api PUT "/alarms/$AID" @{ trigger_at = (Utc -5) } -Token $A                             # 422 must be in the future
Api PUT "/alarms/$AID" @{ trigger_at = (Utc 60); is_triggered = $true } -Token $A       # 422 extra_forbidden
Api PUT /alarms/00000000-0000-0000-0000-000000000000 @{ trigger_at = (Utc 60) } -Token $A   # 404 Alarm not found
Api PUT /alarms/1 @{ trigger_at = (Utc 60) } -Token $A                                  # 422 (not a UUID)
```

### 9.8 Missed starts empty; ack before trigger → 409

```powershell
Api GET /alarms/missed -Token $A
Api POST "/alarms/$AID/ack" -Token $A
```
`[]` with `HTTP 200`, then `{"detail":"Alarm has not been triggered yet","code":"conflict"}` with
`HTTP 409`. `/alarms/missed` returning 200 (not 422) also proves the route order is right.

### 9.9 Simulate the worker firing → missed → ack cycle

Phase 10's worker does this; for now, do it by hand:

```powershell
Psql "UPDATE alarms SET is_triggered = true, triggered_at = now() WHERE id = '$AID';"
Api GET /alarms/missed -Token $A
```
```text
UPDATE 1
[{"alarm_id":"<AID>","task_id":"<TID>","title":"Alarm demo","trigger_at":"2030-01-01T10:00:00Z","triggered_at":"…Z"}]
HTTP 200
```

A triggered alarm can't be rescheduled:

```powershell
Api PUT "/alarms/$AID" @{ trigger_at = (Utc 60) } -Token $A
```
`{"detail":"Alarm has already been triggered","code":"conflict"}`, `HTTP 409`.

Acknowledge it (twice — the second call is a no-op):

```powershell
Api POST "/alarms/$AID/ack" -Token $A
Api POST "/alarms/$AID/ack" -Token $A
Api GET /alarms/missed -Token $A
```
Both acks: `HTTP 200`, `"is_triggered":true`, and the **same** `"acknowledged_at":"…Z"` value.
Then missed is `[]`.

### 9.10 Completed tasks don't report missed alarms

```powershell
Psql "UPDATE alarms SET is_triggered = true, triggered_at = now() WHERE id = '$AID2';"
Api GET /alarms/missed -Token $A                     # 1 entry (AID2)
Api PATCH "/tasks/$TID/complete" -Token $A | Out-Null
Api GET /alarms/missed -Token $A                     # []
Api PUT "/tasks/$TID" @{ status = 'pending' } -Token $A | Out-Null
Api GET /alarms/missed -Token $A                     # AID2 is back
Api POST "/alarms/$AID2/ack" -Token $A | Out-Null
Api GET /alarms/missed -Token $A                     # []
```

### 9.11 Cross-user isolation → 404 everywhere

```powershell
Api GET  "/tasks/$TID/alarms" -Token $B
Api POST "/tasks/$TID/alarms" @{ trigger_at = (Utc 60) } -Token $B
Api PUT  "/alarms/$AID2" @{ trigger_at = (Utc 60) } -Token $B
Api DELETE "/alarms/$AID2" -Token $B
Api POST "/alarms/$AID/ack" -Token $B
Api GET  /alarms/missed -Token $B
```
The first two: `{"detail":"Task not found","code":"not_found"}`, `HTTP 404`.
The next three: `{"detail":"Alarm not found","code":"not_found"}`, `HTTP 404`.
Bob's missed list: `[]`, `HTTP 200`. Then confirm Alice's alarms are untouched:

```powershell
$alarms = (Api GET "/tasks/$TID/alarms" -Token $A)[0] | ConvertFrom-Json
$alarms.Count        # 2
```

### 9.12 Delete → 204; task delete cascades

```powershell
Api DELETE "/alarms/$AID2" -Token $A        # empty body, HTTP 204
Api DELETE "/alarms/$AID2" -Token $A        # 404 Alarm not found
$alarms = (Api GET "/tasks/$TID/alarms" -Token $A)[0] | ConvertFrom-Json
$alarms.Count                               # 1

Api DELETE "/tasks/$TID" -Token $A          # 204
Psql "SELECT count(*) FROM alarms WHERE task_id = '$TID';"
```
The final count is `0`.

### 9.13 The worker query uses the partial index (optional)

```powershell
Psql "SET enable_seqscan = off; EXPLAIN SELECT id FROM alarms WHERE trigger_at <= now() AND is_triggered = false ORDER BY trigger_at LIMIT 100;"
```
Expect `Index Scan using ix_alarms_due on alarms` and **no** `Sort` node. (`enable_seqscan = off`
only stops Postgres from preferring a sequential scan on a near-empty table.)

### 9.14 OpenAPI lists the alarm routes

```powershell
(curl.exe -s http://localhost:8000/openapi.json | ConvertFrom-Json).paths.PSObject.Properties.Name
```
Includes `/api/tasks/{task_id}/alarms`, `/api/alarms/missed`, `/api/alarms/{alarm_id}`,
`/api/alarms/{alarm_id}/ack`.

### 9.15 Swagger flow

1. http://127.0.0.1:8000/docs → **POST /api/auth/login** → copy `access_token`.
2. **Authorize** → paste → *Authorize* → *Close*.
3. **POST /api/tasks** → create → copy the `id`.
4. **POST /api/tasks/{task_id}/alarms** → `{"trigger_at": "2030-01-01T09:00:00Z"}` → 201, copy the
   alarm `id`.
5. **GET /api/tasks/{task_id}/alarms** → one alarm.
6. **GET /api/tasks/{task_id}** → `alarms` embedded.
7. **PUT /api/alarms/{alarm_id}** → new `trigger_at` → 200.
8. **GET /api/alarms/missed** → `[]`.
9. **DELETE /api/alarms/{alarm_id}** → 204.

### 9.16 Earlier phases still hold

```powershell
curl.exe -s http://localhost:8000/api/health
Api GET /auth/me -Token $A
Api GET /tasks -Token $A
python -m alembic check
```
Health `{"status":"ok","database":"ok"}`; `/auth/me` 200; `/tasks` 200; `alembic check` clean.

### 9.17 Clean up

```powershell
Psql "DELETE FROM users WHERE email LIKE '%@x.com';"
```
Users cascade to tasks, which cascade to alarms.

---

## 10. Commit

```powershell
cd c:\task-tracker-backend
git add -A
git status --short     # new migration + alarm_service.py + routers/alarms.py; .env NOT listed
git commit -m "feat(phase5): alarm CRUD, missed/ack endpoints, partial due index"
```

---

## 11. Common errors

| Symptom | Cause / fix |
|---|---|
| `GET /alarms/missed` → 422 `uuid_parsing` | A `GET /alarms/{alarm_id}` route was declared before `/alarms/missed`. Keep `missed` first. |
| Migration's `create_index('ix_alarms_due', …)` has no `postgresql_where` | `postgresql_where=text("is_triggered = false")` missing from the model's `Index`. Regenerate. |
| Autogenerate names the index `ix_alarms_trigger_at` | `Index(...)` has no explicit name. |
| `ix_alarms_trigger_at` still in `\d alarms` | `index=True` left on `trigger_at`. Remove it and regenerate. |
| `AttributeError: … 'Alarm' has no attribute 'triggered_at'` | Model not updated (section 2), or the server wasn't restarted. |
| `column alarms.triggered_at does not exist` | Migration not applied: `python -m alembic upgrade head`. |
| Past `trigger_at` accepted | `trigger_at` typed as `UtcDatetime` instead of `FutureUtcDatetime`. |
| Response shows `+05:30` instead of `Z` | `trigger_at` typed as `AwareDatetime`/`datetime` in the input schema. |
| `MissingGreenlet` after ack | `acknowledged_at = func.now()`. Use `datetime.now(timezone.utc)`. |
| `MissingGreenlet` on an alarm response | Something reads `alarm.task`. `AlarmRead` must only use columns. |
| `/alarms/missed` → 500 after a manual SQL update | Row has `is_triggered = true` but `triggered_at` NULL. Set both, as in 9.9. |
| Missed list still shows an alarm on a completed task | `Task.status == 'pending'` filter missing in `list_missed`. |
| Ack on an untriggered alarm returns 200 | `is_triggered` check missing in `acknowledge_alarm`. |
| Cross-user request returns 200 | A query loads `Alarm` without `.join(Task)` + `Task.user_id == user_id`. |
| JSON body arrives mangled → 422 | PowerShell 5.1 + `curl.exe -d`. Use the `Api` helper. |
| Blank columns from `Select-Object` | PowerShell 5.1 + JSON array. Assign to a variable, then read `.title`. |

---

## 12. Security considerations

- **Ownership is always resolved through the task.** Create/list call `get_owned_task`;
  everything addressed by `alarm_id` uses `get_owned_alarm` (join + `Task.user_id`).
- **`task_id` never comes from the body.** It's a path parameter; `extra="forbid"` turns an attempt
  to send it (or `is_triggered`, `triggered_at`, `acknowledged_at`) into a 422.
- **Cross-user access is a 404**, identical to a nonexistent alarm, so ids can't be probed.
- **State fields are server-owned.** Only the worker sets `is_triggered`/`triggered_at`; only `/ack`
  sets `acknowledged_at`.
- **Bounded output:** `/alarms/missed` is capped at 50 rows.

---

## 13. Phase 5 completion checklist

From `plan.md` lines 548–550, plus the checks above.

- [ ] Migration adds `triggered_at`, `acknowledged_at`; swaps `ix_alarms_trigger_at` for partial `ix_alarms_due`; round-trips; `alembic check` clean
- [ ] `\d alarms` shows `ix_alarms_due btree (trigger_at) WHERE is_triggered = false`
- [ ] Create returns 201; `trigger_at` echoed in UTC (`Z`); `is_triggered: false`, `triggered_at`/`acknowledged_at` null
- [ ] Past (> 60 s), naive, missing `trigger_at` → 422; `task_id` / `is_triggered` in body → 422
- [ ] Unknown task → 404; non-UUID ids → 422
- [ ] List returns the task's alarms, soonest first
- [ ] `GET /api/tasks/{id}` and `GET /api/tasks` embed alarms with the new fields; no `MissingGreenlet`
- [ ] Update reschedules an untriggered alarm; triggered alarm → 409
- [ ] Delete returns 204, then 404; deleting the task removes its alarms
- [ ] Missed/ack cycle: manual trigger → appears in `/missed` → `/ack` → `/missed` empty
- [ ] Ack before trigger → 409; ack twice keeps the first `acknowledged_at`
- [ ] Completed task hides its triggered alarms from `/missed`; re-opening shows them again
- [ ] User B gets 404 on A's alarms for list / create / PUT / DELETE / ack; B's missed list is empty
- [ ] Missing token → 401 on every alarm route
- [ ] Six endpoints visible under **alarms** in Swagger; version `0.5.0`
- [ ] Phase 2–4 checks still pass (health, `/auth/me`, `/tasks`)
- [ ] Committed; `.env` not in git

**Gate:** do not start Phase 6 until every box is ticked.

---

## 14. What later phases build on

For context only.
- **Phase 6** walks this whole flow in Swagger and freezes an `.http`/Postman collection.
- **Phase 10**'s Celery worker claims due alarms with
  `UPDATE alarms SET is_triggered = true, triggered_at = now() WHERE id IN (SELECT … WHERE trigger_at <= now() AND is_triggered = false AND tasks.status = 'pending' … FOR UPDATE SKIP LOCKED LIMIT :n)`.
  That is the query `ix_alarms_due` serves, and the reason `PUT` locks the row.
- **Phase 8**'s Pinia store wraps these endpoints (`createAlarm`, `deleteAlarm`, `fetchMissed`,
  `ackAlarm`); **Phase 14**'s WebSocket client calls `/alarms/missed` after every (re)connect.
- **Phase 17** turns section 9 into pytest cases (create 201, past 422, update-after-trigger 409,
  missed/ack cycle).
