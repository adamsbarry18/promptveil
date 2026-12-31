from __future__ import annotations

from logging import Logger
from typing import NoReturn

from fastapi import HTTPException

from domain.shield.errors import (
    ShieldRequestError,
    internal_error_detail,
)


def raise_http_for_request_error(
    *,
    error: ShieldRequestError,
    context: str,
    logger: Logger,
) -> NoReturn:
    logger.warning(
        "routes.request_error: context=%s code=%s status=%s message=%s",
        context,
        error.code,
        error.status_code,
        error,
    )
    raise HTTPException(status_code=error.status_code, detail=error.to_detail()) from error


def raise_http_for_internal_error(
    *,
    error: Exception,
    context: str,
    logger: Logger,
) -> NoReturn:
    _ = error
    logger.exception("routes.internal_error: context=%s", context)
    raise HTTPException(status_code=500, detail=internal_error_detail()) from error
