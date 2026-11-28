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

    trigger_at: FutureUtcDatetime = Field(..., examples=["2030-01-01T09:00:00+05:30"])


class AlarmUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    trigger_at: FutureUtcDatetime = Field(..., examples=["2030-01-01T09:30:00+05:30"])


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