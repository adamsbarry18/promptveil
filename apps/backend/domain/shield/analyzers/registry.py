from __future__ import annotations

from threading import RLock

from domain.shield.analyzers.base import FileAnalyzer


class AnalyzerRegistry:
    """Thread-safe registry for file analyzer plugins."""

    def __init__(self) -> None:
        self._lock = RLock()
        self._analyzers: dict[str, FileAnalyzer] = {}

    def register(self, *, file_kind: str, analyzer: FileAnalyzer, replace: bool = False) -> None:
        key = _normalize_file_kind(file_kind)
        with self._lock:
            if key in self._analyzers and not replace:
                raise ValueError(f"Analyzer already registered for file kind '{key}'")
            self._analyzers[key] = analyzer

    def get(self, file_kind: str) -> FileAnalyzer | None:
        key = _normalize_file_kind(file_kind)
        with self._lock:
            return self._analyzers.get(key)

    def registered_types(self) -> frozenset[str]:
        with self._lock:
            return frozenset(self._analyzers.keys())

    def clear(self) -> None:
        with self._lock:
            self._analyzers.clear()


def _normalize_file_kind(file_kind: str) -> str:
    key = str(file_kind or "").strip().lower()
    if not key:
        raise ValueError("file_kind must be a non-empty string")
    return key


_default_registry = AnalyzerRegistry()
_default_registry_lock = RLock()
_builtins_registered = False


def _ensure_builtin_analyzers_registered() -> None:
    global _builtins_registered
    if _builtins_registered:
        return

    with _default_registry_lock:
        if _builtins_registered:
            return
        from domain.shield.analyzers.builtin import register_builtin_analyzers

        register_builtin_analyzers(_default_registry)
        _builtins_registered = True


def register_analyzer(
    *,
    file_kind: str,
    analyzer: FileAnalyzer,
    replace: bool = False,
    registry: AnalyzerRegistry | None = None,
) -> None:
    target = registry or _default_registry
    if registry is None:
        _ensure_builtin_analyzers_registered()
    target.register(file_kind=file_kind, analyzer=analyzer, replace=replace)


def get_analyzer(file_kind: str, *, registry: AnalyzerRegistry | None = None) -> FileAnalyzer | None:
    target = registry or _default_registry
    if registry is None:
        _ensure_builtin_analyzers_registered()
    return target.get(file_kind)


def registered_types(*, registry: AnalyzerRegistry | None = None) -> frozenset[str]:
    target = registry or _default_registry
    if registry is None:
        _ensure_builtin_analyzers_registered()
    return target.registered_types()


def reset_default_registry() -> None:
    """Testing helper: clear default registry and force builtin re-registration."""
    global _builtins_registered
    with _default_registry_lock:
        _default_registry.clear()
        _builtins_registered = False
