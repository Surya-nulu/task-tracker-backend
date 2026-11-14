from datetime import timezone
from typing import Annotated, Any, List, Optional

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