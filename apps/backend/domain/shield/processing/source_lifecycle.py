from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType

from domain.shield.processing.analysis import TextUnit
from domain.shield.processing.segments import SegmentMap
from domain.shield.scanners.base import ScanDetection


@dataclass(frozen=True)
class ExtractedSource[DocumentT]:
    """Source document plus normalized text prepared for shared analysis."""

    source_type: str
    source_id: str
    document: DocumentT
    text_units: tuple[TextUnit, ...]
    source_text_by_id: Mapping[str, str]
    segment_map: SegmentMap = field(default_factory=SegmentMap)
    metadata: Mapping[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.source_type or not self.source_id:
            raise ValueError("Extracted source type and id cannot be empty")
        object.__setattr__(
            self,
            "source_text_by_id",
            MappingProxyType(dict(self.source_text_by_id)),
        )
        object.__setattr__(self, "metadata", MappingProxyType(dict(self.metadata)))


@dataclass(frozen=True)
class SourceAnalysis:
    """Source-local detections after normalized offsets have been projected."""

    scan_detections: tuple[ScanDetection, ...]
    overall_risk_score: float
    detections_by_source_id: Mapping[str, tuple[ScanDetection, ...]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "detections_by_source_id",
            MappingProxyType(
                {
                    source_id: tuple(detections)
                    for source_id, detections in self.detections_by_source_id.items()
                }
            ),
        )


@dataclass(frozen=True)
class SanitizationAction:
    """Detections to apply to one source-local text target."""

    source_id: str
    detections: tuple[ScanDetection, ...]


@dataclass(frozen=True)
class SanitizationPlan:
    """Ordered source-local mutations for a source adapter."""

    actions: tuple[SanitizationAction, ...]

    @property
    def has_actions(self) -> bool:
        return bool(self.actions)
