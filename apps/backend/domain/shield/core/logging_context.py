from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

_SCAN_DEBUG_LOGS_ENABLED: ContextVar[bool] = ContextVar(
    "shield_scan_debug_logs_enabled",
    default=True,
)


@contextmanager
def suppress_scan_debug_logs() -> Iterator[None]:
    token = _SCAN_DEBUG_LOGS_ENABLED.set(False)
    try:
        yield
    finally:
        _SCAN_DEBUG_LOGS_ENABLED.reset(token)


def scan_debug_logs_enabled() -> bool:
    return _SCAN_DEBUG_LOGS_ENABLED.get()
