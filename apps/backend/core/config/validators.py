"""Entity-key enforcement and null rejection for config documents."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any


def validate_unit_interval(value: float, *, label: str) -> float:
    """Require ``value`` ∈ [0.0, 1.0]."""
    score = float(value)
    if not 0.0 <= score <= 1.0:
        raise ValueError(f"{label} must be in [0.0, 1.0], got {score}")
    return score


def dotted_paths(mapping: Mapping[str, Any], *, prefix: str = "") -> list[str]:
    """Return leaf key paths in dotted form (stable encounter order)."""
    paths: list[str] = []
    for key, value in mapping.items():
        path = f"{prefix}.{key}" if prefix else str(key)
        if isinstance(value, Mapping) and value:
            paths.extend(dotted_paths(value, prefix=path))
        else:
            paths.append(path)
    return paths


def reject_null_mapping_values(
    mapping: Mapping[str, Any],
    *,
    label: str = "config document",
    prefix: str = "",
) -> None:
    """Fail if a document uses null/empty string for a key that is present."""
    for key, value in mapping.items():
        path = f"{prefix}.{key}" if prefix else str(key)
        if value is None:
            raise ValueError(f"{label} must not use null for {path}; omit the key instead")
        if isinstance(value, str) and value.strip() == "":
            raise ValueError(
                f"{label} must not use empty string for {path}; omit the key instead"
            )
        if isinstance(value, Mapping):
            reject_null_mapping_values(value, label=label, prefix=path)


def enforce_entity_keys_known(
    entity_keys: Mapping[str, Any],
    *,
    known_entities: set[str],
    label: str,
) -> None:
    """Reject entity keys absent from the defaults entity allowlist."""
    unknown = sorted(str(key) for key in entity_keys if str(key) not in known_entities)
    if not unknown:
        return
    known_display = ", ".join(sorted(known_entities)) if known_entities else "(none)"
    raise ValueError(
        f"Unknown entity keys in {label}: {', '.join(unknown)}. "
        f"Declare them under entity_allowlist.entities in defaults first. "
        f"Known entities: {known_display}"
    )
