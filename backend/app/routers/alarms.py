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