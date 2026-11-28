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