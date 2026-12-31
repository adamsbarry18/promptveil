from __future__ import annotations

from contextvars import ContextVar, Token
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from domain.shield.calibration.types import CalibrationArtifact

from domain.shield.config import get_shield_bundle

# Per-scan calibration snapshot. ContextVar is thread/task-local, so parallel
# chunk/unit scans that share a pooled EntityScanner cannot clobber each other.
_CALIBRATION_SCAN_CTX: ContextVar[CalibrationArtifact | None] = ContextVar(
    "shield_calibration_scan_ctx",
    default=None,
)
# Optional outer override (eval candidate). begin_calibration_scan prefers this
# over the process-bundle seed so holdout measures the artifact under review.
_CALIBRATION_OVERRIDE_CTX: ContextVar[CalibrationArtifact | None] = ContextVar(
    "shield_calibration_override_ctx",
    default=None,
)


def span_entities() -> frozenset[str]:
    return frozenset(get_shield_bundle().entity.span.entities)


def push_calibration_artifact(
    artifact: CalibrationArtifact,
) -> Token[CalibrationArtifact | None]:
    """Pin a calibration artifact for nested scans (eval candidate)."""
    return _CALIBRATION_OVERRIDE_CTX.set(artifact)


def pop_calibration_artifact(token: Token[CalibrationArtifact | None]) -> None:
    _CALIBRATION_OVERRIDE_CTX.reset(token)


def begin_calibration_scan() -> Token[CalibrationArtifact | None]:
    """Snapshot calibration for the current scan (override, else process bundle)."""
    override = _CALIBRATION_OVERRIDE_CTX.get()
    if override is not None:
        return _CALIBRATION_SCAN_CTX.set(override)
    return _CALIBRATION_SCAN_CTX.set(get_shield_bundle().calibration)


def end_calibration_scan(token: Token[CalibrationArtifact | None]) -> None:
    _CALIBRATION_SCAN_CTX.reset(token)


def calibration_artifact() -> CalibrationArtifact:
    """Per-scan snapshot; bundle calibration when called outside a scan."""
    ctx = _CALIBRATION_SCAN_CTX.get()
    if ctx is not None:
        return ctx
    return get_shield_bundle().calibration
