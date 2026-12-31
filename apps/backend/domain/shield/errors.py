from __future__ import annotations

from core.json_types import JsonObject


class ShieldRequestError(ValueError):
    """Validation error with stable machine-readable code."""

    def __init__(self, message: str, *, code: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.status_code = status_code

    def to_detail(self) -> JsonObject:
        return {
            "code": self.code,
            "message": str(self),
            "status": self.status_code,
        }


def internal_error_detail(message: str = "Unexpected shield analysis error") -> JsonObject:
    return {
        "code": "internal_error",
        "message": message,
        "status": 500,
    }


def coerce_shield_request_error(
    error: ValueError | ShieldRequestError,
    *,
    code: str,
    status_code: int = 400,
) -> ShieldRequestError:
    if isinstance(error, ShieldRequestError):
        return error
    return ShieldRequestError(str(error), code=code, status_code=status_code)
