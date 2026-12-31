"""Config document lifecycle: schema_version, migrate, atomic write."""

from __future__ import annotations

from collections.abc import Callable, Mapping, MutableMapping
from pathlib import Path
from typing import Any

from core.config.meta import strip_promote_meta
from core.config.types import DocumentType
from core.config.yaml_io import dump_yaml

# Current schema_version per document type.
CURRENT_SCHEMA_VERSION: dict[str, int] = {
    DocumentType.SHIELD_DEFAULTS.value: 3,
    DocumentType.SHIELD_CALIBRATION.value: 3,
    DocumentType.SHIELD_POLICY.value: 3,
    DocumentType.SHIELD_ENGINE.value: 1,
    DocumentType.SHIELD_ENTITY_CATALOG.value: 1,
}

Migrator = Callable[[dict[str, Any], int, int], dict[str, Any]]

_MIGRATORS: dict[str, Migrator] = {}


def register_migrator(document_type: str, migrator: Migrator) -> None:
    """Register a real schema migrator (required before bumping CURRENT_SCHEMA_VERSION)."""
    _MIGRATORS[document_type] = migrator


def schema_version_of(raw: Mapping[str, Any]) -> int:
    if "schema_version" not in raw:
        raise ValueError("schema_version is required")
    value = raw["schema_version"]
    try:
        return int(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"invalid schema_version: {value!r}") from error


def migrate_document(
    document_type: str,
    raw: Mapping[str, Any],
    *,
    target_version: int | None = None,
) -> dict[str, Any]:
    """Normalize ``raw`` to ``target_version`` (default: CURRENT for type).

    Version bumps without a registered migrator are rejected - identity-only
    schema bumps are not allowed.
    """
    if document_type not in CURRENT_SCHEMA_VERSION:
        raise KeyError(f"unknown document type: {document_type}")
    current = CURRENT_SCHEMA_VERSION[document_type]
    target = current if target_version is None else target_version
    version = schema_version_of(raw)
    if version > current:
        raise ValueError(
            f"{document_type}: schema_version={version} is newer than supported {current}"
        )
    if version > target:
        raise ValueError(
            f"{document_type}: cannot migrate down from {version} to {target}"
        )
    payload = dict(raw)
    if version == target:
        payload.setdefault("schema_version", target)
        return payload
    migrator = _MIGRATORS.get(document_type)
    if migrator is None:
        raise ValueError(
            f"{document_type}: schema_version={version} requires a registered migrator "
            f"to reach {target}; identity-only schema bumps are not allowed"
        )
    migrated = migrator(payload, version, target)
    result = dict(migrated)
    result["schema_version"] = target
    return result


def prepare_for_validate(
    document_type: str | DocumentType,
    raw: Mapping[str, Any],
) -> dict[str, Any]:
    """Strip promote meta, migrate, and ensure schema_version before validate."""
    key = document_type.value if isinstance(document_type, DocumentType) else document_type
    return migrate_document(key, strip_promote_meta(dict(raw)))


def atomic_write_yaml(payload: Mapping[str, Any] | MutableMapping[str, Any], destination: Path) -> Path:
    """Write YAML atomically (tmp + replace)."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = destination.with_name(f".{destination.name}.tmp")
    dump_yaml(dict(payload), tmp_path)
    tmp_path.replace(destination)
    return destination
