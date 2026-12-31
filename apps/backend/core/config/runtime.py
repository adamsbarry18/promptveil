"""Process-cached resolve/invalidate for a promoted artifact task."""

from __future__ import annotations

from pathlib import Path
from threading import RLock
from typing import Any

from pydantic import BaseModel

from core.config.resolve import (
    ResolvedTaskConfig,
    configured_promoted_path,
    require_seed_present,
    resolve_task_config,
)
from core.config.spec import TaskSpec

_REGISTRY_LOCK = RLock()
_REGISTRY: dict[str, TaskRuntime[Any]] = {}


class TaskRuntime[T: BaseModel]:
    """Cached loader for one mandatory promoted artifact (lock-safe)."""

    def __init__(self, spec: TaskSpec[T]) -> None:
        self.spec = spec
        self._lock = RLock()
        self._cached: ResolvedTaskConfig[T] | None = None

    def resolve(self) -> ResolvedTaskConfig[T]:
        with self._lock:
            if self._cached is None:
                self._cached = resolve_task_config(self.spec)
            return self._cached

    def invalidate(self) -> None:
        with self._lock:
            self._cached = None

    def ensure_seeded(self, destination: Path | None = None) -> Path:
        """Assert the configured seed/override exists (no copy)."""
        return require_seed_present(self.spec, destination)

    def configured_path(self) -> Path:
        return configured_promoted_path(self.spec)

    def warm(self) -> ResolvedTaskConfig[T]:
        """Assert seed present, then resolve (uniform boot path)."""
        self.ensure_seeded()
        return self.resolve()

    @property
    def config(self) -> T:
        return self.resolve().config

    @property
    def promoted_path(self) -> Path:
        return self.resolve().promoted_path


def get_task_runtime[T: BaseModel](spec: TaskSpec[T]) -> TaskRuntime[T]:
    """Return the process-wide runtime for ``spec`` (create/replace if needed)."""
    with _REGISTRY_LOCK:
        cached = _REGISTRY.get(spec.key)
        if cached is None or cached.spec is not spec:
            runtime = TaskRuntime(spec)
            _REGISTRY[spec.key] = runtime
            return runtime
        return cached


def invalidate_task_runtime(name: str) -> None:
    """Drop the cached runtime for ``name`` (if present)."""
    with _REGISTRY_LOCK:
        runtime = _REGISTRY.pop(name, None)
    if runtime is not None:
        runtime.invalidate()


def warm_all_promoted() -> dict[str, Path]:
    """Assert + resolve every registered promoted task. Call at process boot."""
    from core.config.registry import all_task_names, get_task_spec

    warmed: dict[str, Path] = {}
    for name in all_task_names():
        runtime = get_task_runtime(get_task_spec(name))
        resolved = runtime.warm()
        warmed[name] = resolved.promoted_path
    return warmed
