"""Shield entity allowlist helpers (defaults layer)."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from core.config.validators import enforce_entity_keys_known, reject_null_mapping_values
from domain.shield.calibration.types import THRESHOLD_MAX, THRESHOLD_MIN
from domain.shield.config.defaults import (
    SHIELD_DEFAULTS_PATH,
    resolve_shield_defaults,
)
from domain.shield.config.schemas import EntityAllowlist

MISSING_ALLOWLISTED_THRESHOLDS_PREFIX = (
    "thresholds missing allowlisted entities (fail-closed): "
)


def defaults_entity_allowlist(
    defaults_path: Path = SHIELD_DEFAULTS_PATH,
) -> EntityAllowlist:
    """Entity allowlist section of the defaults layer."""
    defaults, _ = resolve_shield_defaults(defaults_path)
    return defaults.entity_allowlist


def missing_allowlisted_thresholds(
    thresholds: Mapping[str, object],
    *,
    allowlist_entities: set[str] | None = None,
) -> list[str]:
    """Return sorted allowlisted entities missing from ``thresholds`` (fail-closed)."""
    known = (
        allowlist_entities
        if allowlist_entities is not None
        else set(defaults_entity_allowlist().entities)
    )
    return sorted(known - set(thresholds))


def require_allowlisted_thresholds(
    thresholds: Mapping[str, object],
    *,
    allowlist_entities: set[str] | None = None,
) -> None:
    """Raise if any allowlisted entity lacks an explicit cutoff (boot + promote)."""
    missing = missing_allowlisted_thresholds(
        thresholds,
        allowlist_entities=allowlist_entities,
    )
    if missing:
        raise ValueError(MISSING_ALLOWLISTED_THRESHOLDS_PREFIX + ", ".join(missing))


def validate_thresholds_payload(
    thresholds: Mapping[str, object],
    *,
    known_entities: set[str] | None = None,
) -> dict[str, float]:
    """Validate a flat entity → cutoff map destined for calibration ``thresholds``."""
    reject_null_mapping_values(thresholds, label="thresholds")
    if not thresholds:
        raise ValueError("thresholds payload must be a non-empty flat entity → float map")

    flat: dict[str, float] = {}
    for key, value in thresholds.items():
        if not isinstance(value, (int, float)):
            raise ValueError("thresholds must be a flat entity → float map")
        score = float(value)
        if not THRESHOLD_MIN <= score <= THRESHOLD_MAX:
            raise ValueError(
                f"thresholds.{key}={score} outside [{THRESHOLD_MIN}, {THRESHOLD_MAX}]"
            )
        flat[str(key)] = score

    known = known_entities if known_entities is not None else set(defaults_entity_allowlist().entities)
    enforce_entity_keys_known(flat, known_entities=known, label="thresholds")
    return flat
