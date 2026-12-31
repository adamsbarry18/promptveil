"""Process-scoped config hub: promoted caches + domain recomposers."""

from __future__ import annotations

from collections.abc import Callable
from threading import RLock
from typing import Any

from core.config.runtime import invalidate_task_runtime

_Recomposer = Callable[[], Any]

_LOCK = RLock()
_RECOMPOSERS: dict[str, _Recomposer] = {}


def register_recomposer(name: str, recomposer: _Recomposer) -> None:
    """Register a domain recomposer invoked after promoted invalidate.

    Idempotent: safe to call from ``init_*_runtime``. Prefer this over
    import side-effects in promotion modules.
    """
    with _LOCK:
        _RECOMPOSERS[name] = recomposer


def recompose(name: str) -> Any | None:
    """Run the registered recomposer for ``name`` (if any)."""
    with _LOCK:
        recomposer = _RECOMPOSERS.get(name)
    if recomposer is None:
        return None
    return recomposer()


def invalidate_and_recompose(name: str) -> Any | None:
    """Drop promoted TaskRuntime cache, then recompose the domain snapshot.

    Invalidation happens once here. Recomposers must not invalidate the same
    task again (use ``invalidate_promoted=False``).
    """
    invalidate_task_runtime(name)
    return recompose(name)
