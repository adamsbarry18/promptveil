"""Central registry of shield config task specs."""

from __future__ import annotations

from collections.abc import Callable

from core.config.paths import resolve_under_ai_root
from core.config.spec import TaskSpec
from core.config.types import DocumentType, PolicyEnforcement, TaskName

PACKAGED_SEEDS_ROOT = resolve_under_ai_root("configs", "runtime", "seeds")

SHIELD_CALIBRATION_BASENAME = "shield.calibration.yml"
PROMOTED_CALIBRATION_ENV = "SHIELD_CALIBRATION_FILE"


def _lazy_shield_calibration_spec() -> TaskSpec:
    from domain.shield.calibration import migrate as _migrate  # noqa: F401
    from domain.shield.calibration.types import CalibrationArtifact

    return TaskSpec(
        name=TaskName.SHIELD_CALIBRATION,
        model=CalibrationArtifact,
        packaged_seed_path=PACKAGED_SEEDS_ROOT / SHIELD_CALIBRATION_BASENAME,
        promoted_env=PROMOTED_CALIBRATION_ENV,
        document_type=DocumentType.SHIELD_CALIBRATION,
        policy_enforcement=frozenset({PolicyEnforcement.SNAPSHOT}),
    )


_LAZY: dict[str, Callable[[], TaskSpec]] = {
    TaskName.SHIELD_CALIBRATION.value: _lazy_shield_calibration_spec,
}

_SPECS: dict[str, TaskSpec] = {}


def get_task_spec(name: str | TaskName) -> TaskSpec:
    """Return the registered TaskSpec for ``name``."""
    key = name.value if isinstance(name, TaskName) else name
    if key not in _SPECS:
        factory = _LAZY.get(key)
        if factory is None:
            raise KeyError(f"unknown task config: {key!r}")
        _SPECS[key] = factory()
    return _SPECS[key]


def shield_calibration_spec() -> TaskSpec:
    return get_task_spec(TaskName.SHIELD_CALIBRATION)


def all_task_names() -> tuple[str, ...]:
    return tuple(_LAZY.keys())
