import uuid
from typing import List, Optional

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.dependencies.auth import CurrentUser
from app.schemas.common import ErrorResponse, ValidationErrorResponse
from app.schemas.task import TaskCreate, TaskRead, TaskStatus, TaskUpdate
from app.services import task_service

router = APIRouter(
    prefix="/tasks",
    tags=["tasks"],
    responses={
        401: {"model": ErrorResponse, "description": "Missing, invalid or expired token"},
        422: {"model": ValidationErrorResponse},
    },
)

NOT_FOUND = {404: {"model": ErrorResponse, "description": "Task not found (or not yours)"}}


@router.post("", response_model=TaskRead, status_code=status.HTTP_201_CREATED, summary="Create a task")
async def create_task(
    body: TaskCreate, user: CurrentUser, db: AsyncSession = Depends(get_db)
) -> TaskRead:
    task = await task_service.create_task(db, user.id, body)
    return TaskRead.model_validate(task)


@router.get("", response_model=List[TaskRead], summary="List your tasks, newest first")
async def list_tasks(
    response: Response,
    user: CurrentUser,
    db: AsyncSession = Depends(get_db),
    # Named status_filter so it doesn't shadow fastapi.status; still ?status= on the wire.
    status_filter: Optional[TaskStatus] = Query(None, alias="status"),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> List[TaskRead]:
    tasks, total = await task_service.list_tasks(
        db, user.id, status=status_filter, limit=limit, offset=offset
    )
    response.headers["X-Total-Count"] = str(total)
    return [TaskRead.model_validate(task) for task in tasks]


@router.get("/{task_id}", response_model=TaskRead, summary="Get one task", responses=NOT_FOUND)
async def get_task(
    task_id: uuid.UUID, user: CurrentUser, db: AsyncSession = Depends(get_db)
) -> TaskRead:
    task = await task_service.get_task(db, user.id, task_id)
    return TaskRead.model_validate(task)


@router.put(
    "/{task_id}",
    response_model=TaskRead,
    summary="Update a task (only the fields you send change)",
    responses=NOT_FOUND,
)
async def update_task(
    task_id: uuid.UUID, body: TaskUpdate, user: CurrentUser, db: AsyncSession = Depends(get_db)
) -> TaskRead:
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
    await task_service.delete_task(db, user.id, task_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)