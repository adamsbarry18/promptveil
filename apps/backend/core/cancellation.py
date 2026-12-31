from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager, suppress
from contextvars import ContextVar


class CancellationError(Exception):
    """Raised when cooperative cancellation is requested."""


_current_checker: ContextVar[Callable[[], bool] | None] = ContextVar("_current_checker", default=None)


def is_cancelled() -> bool:
    checker = _current_checker.get()
    return bool(checker and checker())


def raise_if_cancelled() -> None:
    if is_cancelled():
        raise CancellationError("Shield analysis cancelled")


@asynccontextmanager
async def cancellation_scope(cancel_check: Callable[[], bool] | None) -> AsyncIterator[None]:
    """
    Async context manager that wires a cooperative cancellation callback into the current task.

    When the callback returns True, the current asyncio task is cancelled and cancellation propagates
    through normal asyncio CancelledError semantics. The callback is also exposed via the
    `is_cancelled()` helper for synchronous helpers that opt into cooperative checks.
    """

    token = _current_checker.set(cancel_check)
    monitor_task: asyncio.Task[None] | None = None

    try:
        if cancel_check:
            current_task = asyncio.current_task()

            async def _monitor_cancellation() -> None:
                try:
                    if cancel_check():
                        if current_task and not current_task.cancelled():
                            current_task.cancel()
                        return
                    while True:
                        await asyncio.sleep(0.1)
                        if cancel_check():
                            if current_task and not current_task.cancelled():
                                current_task.cancel()
                            break
                except asyncio.CancelledError:
                    pass

            monitor_task = asyncio.create_task(_monitor_cancellation())

        yield
    finally:
        if monitor_task:
            monitor_task.cancel()
            with suppress(asyncio.CancelledError):
                await monitor_task
        _current_checker.reset(token)
