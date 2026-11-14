import uuid
from typing import List, Optional, Tuple

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.models import Task
from app.schemas.task import TaskCreate, TaskStatus, TaskUpdate


async def get_owned_task(db: AsyncSession, user_id: uuid.UUID, task_id: uuid.UUID) -> Task:
    task = await db.scalar(select(Task).where(Task.id == task_id, Task.user_id == user_id))
    if task is None:
        # 404, not 403: never confirm that another user's task exists.
        raise NotFoundError("Task not found")
    return task


async def create_task(db: AsyncSession, user_id: uuid.UUID, data: TaskCreate) -> Task:
    # alarms=[] marks the collection as loaded. Without it, serialising the
    # freshly committed task would lazy-load alarms, which async cannot do.
    task = Task(user_id=user_id, alarms=[], **data.model_dump())
    db.add(task)
    await db.commit()
    return task


async def list_tasks(
    db: AsyncSession,
    user_id: uuid.UUID,
    *,
    status: Optional[TaskStatus],
    limit: int,
    offset: int,
) -> Tuple[List[Task], int]:
    filters = [Task.user_id == user_id]
    if status is not None:
        filters.append(Task.status == status.value)

    total = await db.scalar(select(func.count()).select_from(Task).where(*filters))
    rows = await db.scalars(
        select(Task)
        .where(*filters)
        .order_by(Task.created_at.desc(), Task.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return list(rows), total or 0


async def get_task(db: AsyncSession, user_id: uuid.UUID, task_id: uuid.UUID) -> Task:
    return await get_owned_task(db, user_id, task_id)


async def update_task(
    db: AsyncSession, user_id: uuid.UUID, task_id: uuid.UUID, data: TaskUpdate
) -> Task:
    task = await get_owned_task(db, user_id, task_id)
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(task, field, value)
    await db.commit()
    return task


async def complete_task(db: AsyncSession, user_id: uuid.UUID, task_id: uuid.UUID) -> Task:
    task = await get_owned_task(db, user_id, task_id)
    task.status = TaskStatus.COMPLETED.value
    await db.commit()
    return task


async def delete_task(db: AsyncSession, user_id: uuid.UUID, task_id: uuid.UUID) -> None:
    task = await get_owned_task(db, user_id, task_id)
    await db.delete(task)
    await db.commit()