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