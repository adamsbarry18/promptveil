"""Mandatory promoted artifact resolution.

Runtime loads the packaged seed by default. Optional ``AI_PROMOTED_*`` env vars
override the path (tests / debug). There is no ops volume or copy-on-boot.
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from core.config.meta import strip_promote_meta
from core.config.provenance import (
    ConfigLayer,
    ProvenanceMap,
    ServedFrom,
    record_for_document,
    stamp_document,
)
from core.config.spec import TaskSpec
from core.config.yaml_io import load_mapping

_DISABLED_PATH_VALUES = frozenset({"", "0", "false", "none", "off"})


@dataclass(frozen=True)
class ResolvedTaskConfig[T: BaseModel]:
    """Effective promoted config for one task, with provenance."""

    name: str
    config: T
    provenance: ProvenanceMap
    promoted_path: Path
    served_from: ServedFrom
    content_hash: str | None = None


def report_sidecar_path(artifact_path: Path) -> Path:
    """Canonical report sidecar: ``foo.yml`` → ``foo.report.json``."""
    return artifact_path.with_name(artifact_path.stem + ".report.json")


def content_hash_of(path: Path) -> str:
    digest = hashlib.sha256()
    digest.update(path.read_bytes())
    return digest.hexdigest()


def configured_promoted_path(spec: TaskSpec[Any]) -> Path:
    """Return override env path when set, else the packaged seed path."""
    env_value = os.environ.get(spec.promoted_env)
    if env_value is not None:
        normalized = env_value.strip().lower()
        if normalized in _DISABLED_PATH_VALUES:
            raise FileNotFoundError(
                f"{spec.key}: promoted layer is mandatory; "
                f"unset {spec.promoted_env}=off / false / none"
            )
        return Path(env_value).expanduser().resolve()
    return spec.packaged_seed_path.resolve()


def require_seed_present(spec: TaskSpec[Any], path: Path | None = None) -> Path:
    """Assert the configured seed/override file exists; return its path."""
    dest = (path if path is not None else configured_promoted_path(spec)).resolve()
    if dest.is_file():
        return dest
    packaged = spec.packaged_seed_path.resolve()
    raise FileNotFoundError(
        f"{spec.key}: mandatory promoted config missing at {dest}. "
        f"Expected packaged seed at {packaged}"
    )


def _served_from(spec: TaskSpec[Any], path: Path) -> ServedFrom:
    if path.resolve() == spec.packaged_seed_path.resolve():
        return ServedFrom.PACKAGED
    return ServedFrom.OVERRIDE


def _load_promoted(spec: TaskSpec[Any]) -> tuple[dict[str, Any], Path, str]:
    path = require_seed_present(spec)
    return load_mapping(path), path, content_hash_of(path)


def resolve_document[T: BaseModel](
    path: Path,
    model: type[T],
    *,
    label: str = "document",
    document_type: str | None = None,
) -> T:
    """Load a single base/contract YAML|JSON file and validate as ``model``."""
    resolved = path.expanduser().resolve()
    if not resolved.is_file():
        raise FileNotFoundError(f"{label}: missing at {resolved}")
    raw = load_mapping(resolved)
    if document_type is not None:
        from core.config.lifecycle import prepare_for_validate

        raw = prepare_for_validate(document_type, raw)
    else:
        raw = strip_promote_meta(raw)
    return model.model_validate(raw)


def resolve_task_config[T: BaseModel](spec: TaskSpec[T]) -> ResolvedTaskConfig[T]:
    """Load the mandatory promoted artifact and validate as ``spec.model``."""
    promoted_raw, promoted_path, digest = _load_promoted(spec)
    promoted_at = promoted_raw.get("promoted_at")
    run_id = promoted_raw.get("run_id")
    if spec.document_type is not None:
        from core.config.lifecycle import prepare_for_validate

        merged = prepare_for_validate(spec.document_type, promoted_raw)
    else:
        merged = strip_promote_meta(promoted_raw)
    served = _served_from(spec, promoted_path)
    record = record_for_document(
        layer=ConfigLayer.MODEL,
        path=promoted_path,
        served_from=served,
        content_hash=digest,
        promoted_at=str(promoted_at) if promoted_at is not None else None,
        run_id=str(run_id) if run_id is not None else None,
    )
    provenance = stamp_document(spec.key, record)
    return ResolvedTaskConfig(
        name=spec.key,
        config=spec.model.model_validate(merged),
        provenance=provenance,
        promoted_path=promoted_path,
        served_from=served,
        content_hash=digest,
    )
