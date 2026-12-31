from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType


@dataclass(frozen=True)
class TextSegment:
    """A source-local text range embedded in a normalized text unit."""

    source_id: str
    start: int
    end: int
    source_start: int = 0
    metadata: Mapping[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.source_id:
            raise ValueError("Text segment source_id cannot be empty")
        if self.start < 0 or self.end < self.start or self.source_start < 0:
            raise ValueError("Text segment offsets must satisfy 0 <= start <= end and source_start >= 0")
        object.__setattr__(self, "metadata", MappingProxyType(dict(self.metadata)))


@dataclass(frozen=True)
class SegmentProjection:
    """Intersection of a text-unit span with one source-local segment."""

    segment: TextSegment
    start: int
    end: int


@dataclass(frozen=True)
class SegmentMap:
    """Projects normalized text-unit offsets back to source-local offsets."""

    segments_by_unit_id: Mapping[str, tuple[TextSegment, ...]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        normalized: dict[str, tuple[TextSegment, ...]] = {}
        for unit_id, segments in self.segments_by_unit_id.items():
            if not unit_id:
                raise ValueError("Segment map unit_id cannot be empty")

            ordered = tuple(segments)
            previous_end: int | None = None
            for segment in ordered:
                if previous_end is not None and segment.start < previous_end:
                    raise ValueError(f"Segments for {unit_id} must not overlap")
                previous_end = segment.end
            normalized[unit_id] = ordered

        object.__setattr__(self, "segments_by_unit_id", MappingProxyType(normalized))

    @classmethod
    def from_segments(
        cls,
        segments_by_unit_id: Mapping[str, Iterable[TextSegment]],
    ) -> SegmentMap:
        return cls(
            segments_by_unit_id={
                unit_id: tuple(segments) for unit_id, segments in segments_by_unit_id.items()
            }
        )

    def segments_for(self, unit_id: str) -> tuple[TextSegment, ...]:
        return self.segments_by_unit_id.get(unit_id, ())

    def project_span(self, *, unit_id: str, start: int, end: int) -> tuple[SegmentProjection, ...]:
        if end <= start:
            return ()

        projections: list[SegmentProjection] = []
        for segment in self.segments_for(unit_id):
            overlap_start = max(start, segment.start)
            overlap_end = min(end, segment.end)
            if overlap_end <= overlap_start:
                continue
            projections.append(
                SegmentProjection(
                    segment=segment,
                    start=segment.source_start + overlap_start - segment.start,
                    end=segment.source_start + overlap_end - segment.start,
                )
            )
        return tuple(projections)
