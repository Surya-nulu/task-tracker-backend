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