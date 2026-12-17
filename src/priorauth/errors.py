"""Stable error codes and the base application error.

API responses carry the code and a safe message; never document text, secrets or stack traces.
"""

from collections.abc import Mapping
from enum import StrEnum


class ErrorCode(StrEnum):
    INTERNAL = "internal_error"
    VALIDATION = "validation_error"
    NOT_FOUND = "not_found"
    CONFLICT = "conflict"
    DATABASE_UNAVAILABLE = "database_unavailable"


_DEFAULT_STATUS: Mapping[ErrorCode, int] = {
    ErrorCode.INTERNAL: 500,
    ErrorCode.VALIDATION: 422,
    ErrorCode.NOT_FOUND: 404,
    ErrorCode.CONFLICT: 409,
    ErrorCode.DATABASE_UNAVAILABLE: 503,
}


class AppError(Exception):
    """An expected failure with a stable code that callers and the API can rely on."""

    def __init__(
        self,
        code: ErrorCode,
        message: str,
        *,
        status_code: int | None = None,
        details: Mapping[str, object] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code if status_code is not None else _DEFAULT_STATUS[code]
        self.details: dict[str, object] = dict(details or {})

    def to_dict(self) -> dict[str, object]:
        body: dict[str, object] = {"code": self.code.value, "message": self.message}
        if self.details:
            body["details"] = self.details
        return body
