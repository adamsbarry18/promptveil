"""Process-wide shield effective config (defaults ⊕ calibration ⊕ registry)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from threading import RLock

from core.config.enforcement import enforce_online_snapshot
from core.config.hub import register_recomposer
from core.config.provenance import ConfigLayer, ProvenanceMap, ServedFrom, record_for_document, stamp_document
from core.config.registry import shield_calibration_spec
from core.config.runtime import get_task_runtime, invalidate_task_runtime
from core.config.store import invalidate_documents
from core.config.types import DocumentType, ReloadPolicy
from domain.shield.calibration.types import CalibrationArtifact
from domain.shield.config.allowlist import require_allowlisted_thresholds
from domain.shield.config.catalog import EntityRegistry
from domain.shield.config.defaults import (
    SHIELD_DEFAULTS_PATH,
    SHIELD_DEFAULTS_SPEC,
    resolve_shield_defaults,
)
from domain.shield.config.schemas import (
    ChunkingConfig,
    ConcurrencyConfig,
    EntityAllowlist,
    EntityConfig,
    ShieldDefaults,
    JsonPreprocessingConfig,
    ParallelismConfig,
    PdfArtifactConfig,
    PdfDeliveryConfig,
    PdfOcrConfig,
    RegexConfig,
    ResourceLimitsConfig,
)


@dataclass(frozen=True)
class ShieldConfigBundle:
    """Resolved online shield configuration for one process generation.

    Immutable snapshot: readers may hold a reference across a request.
    Prefer ``bundle.defaults.*`` / ``bundle.calibration.*`` for explicit layers;
    section properties below are hot-path sugar used by scanners/sources.
    """

    defaults: ShieldDefaults
    calibration: CalibrationArtifact
    registry: EntityRegistry
    provenance: ProvenanceMap
    defaults_path: Path
    calibration_path: Path
    calibration_served_from: ServedFrom
    reload_policy: dict[str, ReloadPolicy]
    generation: int = 0
    content_hash: str | None = None

    @property
    def entity_allowlist(self) -> EntityAllowlist:
        return self.defaults.entity_allowlist

    @property
    def entity(self) -> EntityConfig:
        return self.defaults.entity

    @property
    def chunking(self) -> ChunkingConfig:
        return self.defaults.chunking

    @property
    def regex(self) -> RegexConfig:
        return self.defaults.regex

    @property
    def json_preprocessing(self) -> JsonPreprocessingConfig:
        return self.defaults.json_preprocessing

    @property
    def parallelism(self) -> ParallelismConfig:
        return self.defaults.parallelism

    @property
    def pdf_ocr(self) -> PdfOcrConfig:
        return self.defaults.pdf_ocr

    @property
    def concurrency(self) -> ConcurrencyConfig:
        return self.defaults.concurrency

    @property
    def pdf_delivery(self) -> PdfDeliveryConfig:
        return self.defaults.pdf_delivery

    @property
    def pdf_artifact(self) -> PdfArtifactConfig:
        return self.defaults.pdf_artifact

    @property
    def resource_limits(self) -> ResourceLimitsConfig:
        return self.defaults.resource_limits


# Knobs that require process restart after defaults change (pools / OCR / slots).
_RESTART_REQUIRED_PREFIXES = (
    "concurrency.",
    "pdf_ocr.",
    "parallelism.",
    "regex.max_inflight_regex_tasks",
)


def _reload_policy_map(defaults: ShieldDefaults) -> dict[str, ReloadPolicy]:
    from core.config.validators import dotted_paths

    leaves = dotted_paths(defaults.model_dump(mode="python"))
    out: dict[str, ReloadPolicy] = {}
    for key in leaves:
        if any(key == p or key.startswith(p) for p in _RESTART_REQUIRED_PREFIXES):
            out[key] = ReloadPolicy.RESTART_REQUIRED
        else:
            out[key] = ReloadPolicy.HOT
    return out


def _drop_document_caches() -> None:
    invalidate_documents(
        SHIELD_DEFAULTS_SPEC.key,
        DocumentType.SHIELD_ENGINE.value,
        DocumentType.SHIELD_ENTITY_CATALOG.value,
        DocumentType.SHIELD_POLICY.value,
    )


_LOCK = RLock()
_BUNDLE: ShieldConfigBundle | None = None
_GENERATION = 0


def compose_shield_config(
    defaults_path: Path | None = None,
    *,
    generation: int = 0,
) -> ShieldConfigBundle:
    """Compose defaults + mandatory calibration into an effective view (no process cache).

    Online boot reads intentions from ``calibration.policy_snapshot`` only —
    the offline policy YAML is not loaded on the online path. Threshold
    coverage is the allowlist (fail closed if any allowlisted entity lacks a
    threshold).
    """
    path = defaults_path if defaults_path is not None else SHIELD_DEFAULTS_PATH
    defaults, provenance = resolve_shield_defaults(path)
    spec = shield_calibration_spec()
    resolved = get_task_runtime(spec).resolve()
    calibration = resolved.config
    enforce_online_snapshot(spec, policy_snapshot=calibration.policy_snapshot)
    registry = EntityRegistry.from_allowlist(defaults.entity_allowlist)
    registry.require_subset(set(calibration.thresholds), label="thresholds")
    require_allowlisted_thresholds(
        calibration.thresholds,
        allowlist_entities=set(registry.entities),
    )

    snapshot_entities = set(calibration.policy_snapshot)
    registry.require_subset(snapshot_entities, label="calibration.policy_snapshot")

    merged_provenance = dict(provenance)
    merged_provenance.update(resolved.provenance)
    snapshot_record = record_for_document(
        layer=ConfigLayer.POLICY,
        path=resolved.promoted_path,
        served_from=resolved.served_from,
        content_hash=resolved.content_hash,
    )
    merged_provenance.update(stamp_document("policy_snapshot", snapshot_record))

    return ShieldConfigBundle(
        defaults=defaults,
        calibration=calibration,
        registry=registry,
        provenance=merged_provenance,
        defaults_path=path.expanduser().resolve(),
        calibration_path=resolved.promoted_path,
        calibration_served_from=resolved.served_from,
        reload_policy=_reload_policy_map(defaults),
        generation=generation,
        content_hash=resolved.content_hash,
    )


def init_shield_runtime(defaults_path: Path | None = None) -> ShieldConfigBundle:
    """Load and cache the process-wide shield bundle. Call at API/worker startup."""
    global _BUNDLE, _GENERATION
    register_recomposer(shield_calibration_spec().key, _shield_recomposer)
    with _LOCK:
        next_gen = _GENERATION + 1
        bundle = compose_shield_config(defaults_path, generation=next_gen)
        from domain.shield.core.concurrency import init_concurrency

        init_concurrency(bundle)
        _GENERATION = next_gen
        _BUNDLE = bundle
        return _BUNDLE


def recompose_shield_runtime(
    defaults_path: Path | None = None,
    *,
    invalidate_promoted: bool = True,
) -> ShieldConfigBundle:
    """Drop document caches, reload promoted calibration, and swap the process bundle.

    Prefer this after promote over :func:`clear_shield_runtime` so the serving
    process never observes a missing bundle. Does not resize concurrency pools —
    restart when ``reload_policy`` marks keys as ``restart_required``.

    When called from the config hub after promote, pass
    ``invalidate_promoted=False`` (hub already invalidated once).
    """
    _drop_document_caches()
    if invalidate_promoted:
        invalidate_task_runtime(shield_calibration_spec().key)
    return init_shield_runtime(defaults_path)


def get_shield_bundle() -> ShieldConfigBundle:
    """Return the current immutable process snapshot (generation-stamped)."""
    with _LOCK:
        if _BUNDLE is None:
            raise RuntimeError(
                "shield runtime not initialized; call init_shield_runtime() at process start"
            )
        return _BUNDLE


def ensure_shield_runtime(defaults_path: Path | None = None) -> ShieldConfigBundle:
    """Return the process bundle, initializing once if needed (offline / CLI paths).

    Online API/workers must still call :func:`init_shield_runtime` at startup so
    boot fails closed before serving traffic. Offline eval, ZenML steps, and CLIs
    may call this helper instead of requiring an explicit init.
    """
    with _LOCK:
        if _BUNDLE is not None:
            return _BUNDLE
    return init_shield_runtime(defaults_path)


def clear_shield_runtime() -> None:
    """Drop process bundle + related caches (tests only).

    Does **not** resize concurrency or regex pools — restart the process to apply
    new concurrency limits after a config change. Production promote paths should
    call :func:`recompose_shield_runtime` instead.
    """
    global _BUNDLE
    with _LOCK:
        _BUNDLE = None
    _drop_document_caches()
    invalidate_task_runtime(shield_calibration_spec().key)


def _shield_recomposer() -> ShieldConfigBundle:
    return recompose_shield_runtime(invalidate_promoted=False)
