from __future__ import annotations

from collections.abc import Mapping
from typing import Protocol

from domain.shield.analyzers.base import HasSourceText, HasSourceTextById
from domain.shield.artifacts.models import SourceArtifact
from domain.shield.core.models import ScanProfile
from domain.shield.processing.analysis import build_matches
from domain.shield.scanners.base import ScanDetection


class HasScanResult(Protocol):
    scan_detections: list[ScanDetection]
    overall_risk_score: float


def build_matches_payload(
    *,
    analysis_result: HasSourceText | HasSourceTextById | HasScanResult | object,
    source_id: str,
) -> dict[str, object]:
    """Build match fields for any source result."""
    source_text = analysis_result.source_text if isinstance(analysis_result, HasSourceText) else None
    source_text_by_id = (
        analysis_result.source_text_by_id
        if isinstance(analysis_result, HasSourceTextById)
        else None
    )
    detections = getattr(analysis_result, "scan_detections", None) or []
    matches = build_matches(
        list(detections),
        source_text=source_text,
        source_text_by_id=source_text_by_id,
        source_id=source_id,
    )
    return {"matches": matches}


def build_source_output_payload(
    *,
    source_id: str,
    source_type: str,
    analysis_result: HasScanResult | object,
    profile: ScanProfile,
    artifacts: list[SourceArtifact] | None = None,
    extra: Mapping[str, object] | None = None,
) -> dict[str, object]:
    """Build the normalized per-source response (artifacts[] only)."""
    _ = profile  # reserved for future profile-aware payload enrichment
    source_artifacts = list(artifacts or [])
    detections = list(getattr(analysis_result, "scan_detections", None) or [])
    risk = float(getattr(analysis_result, "overall_risk_score", 0.0) or 0.0)
    payload: dict[str, object] = {
        "source_id": source_id,
        "source_type": source_type,
        "scan_detections": detections,
        "overall_risk_score": risk,
        "artifacts": [artifact.model_dump(mode="json", exclude_none=True) for artifact in source_artifacts],
        **build_matches_payload(
            analysis_result=analysis_result,
            source_id=source_id,
        ),
    }
    if extra:
        payload.update(extra)
    return payload
