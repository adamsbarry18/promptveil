from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from domain.shield.config import get_shield_bundle
from domain.shield.core.models import ScanProfile
from domain.shield.processing.analysis import (
    MultiTextUnitAnalysisResult,
    TextUnit,
    TextUnitProgressUpdate,
    analyze_text_units,
    filter_detections_for_redaction,
)
from domain.shield.processing.anonymizers import default_anonymizer
from domain.shield.processing.segments import SegmentMap, TextSegment
from domain.shield.processing.source_lifecycle import (
    ExtractedSource,
    SanitizationAction,
    SanitizationPlan,
    SourceAnalysis,
)
from domain.shield.scanners.base import ScanDetection
from domain.shield.sources.xlsx_document import (
    XlsxCellContext,
    XlsxDocument,
    extract_xlsx_document,
    render_xlsx_document,
)

_XLSX_CELL_BATCH_SEPARATOR = "\n"


def _xlsx_cell_batch_max_chars() -> int:
    return max(1, get_shield_bundle().chunking.default_chunk_size)


@dataclass(frozen=True)
class XlsxShieldAnalysisResult:
    """Shield analysis result for XLSX content."""

    scan_detections: list[ScanDetection]
    overall_risk_score: float
    sanitized_xlsx_bytes: bytes
    source_text_by_id: dict[str, str]


def analyze_xlsx_with_shield(
    *,
    profile: ScanProfile,
    xlsx_bytes: bytes,
    text_unit_progress_callback: Callable[[TextUnitProgressUpdate], None] | None = None,
) -> XlsxShieldAnalysisResult:
    """Analyze and sanitize XLSX cell text content."""
    source = _extract_xlsx_source(xlsx_bytes)
    unit_analysis = analyze_text_units(
        text_units=list(source.text_units),
        profile=profile,
        progress_callback=text_unit_progress_callback,
    )
    source_analysis = _project_xlsx_analysis(
        source=source,
        unit_analysis=unit_analysis,
        profile=profile,
    )
    sanitization_plan = _build_xlsx_sanitization_plan(
        source=source,
        source_analysis=source_analysis,
        profile=profile,
    )
    sanitized_xlsx_bytes = _apply_xlsx_sanitization_plan(source, sanitization_plan)

    return XlsxShieldAnalysisResult(
                scan_detections=list(source_analysis.scan_detections),
        overall_risk_score=source_analysis.overall_risk_score,
        sanitized_xlsx_bytes=sanitized_xlsx_bytes,
        source_text_by_id=dict(source.source_text_by_id),
    )


def _extract_xlsx_source(xlsx_bytes: bytes) -> ExtractedSource[XlsxDocument]:
    document = extract_xlsx_document(xlsx_bytes)
    text_units, segment_map = _to_batched_text_units(document.ordered_cell_contexts)
    source_text_by_id = {context.source_id: context.text for context in document.ordered_cell_contexts}
    return ExtractedSource(
        source_type="xlsx",
        source_id="xlsx",
        document=document,
        text_units=tuple(text_units),
        source_text_by_id=source_text_by_id,
        segment_map=segment_map,
        metadata={"cell_count": len(document.ordered_cell_contexts)},
    )


def _project_xlsx_analysis(
    *,
    source: ExtractedSource[XlsxDocument],
    unit_analysis: MultiTextUnitAnalysisResult,
    profile: ScanProfile,
) -> SourceAnalysis:
    cell_detections_by_source_id: dict[str, list[ScanDetection]] = defaultdict(list)
    overall_risk_score = 0.0
    for text_unit_analysis in unit_analysis.unit_analyses:
        unit_has_projected_detection = False
        for detection in text_unit_analysis.scan_result.scan_detections:
            projected_detections = _project_detection_to_cells(
                source=source,
                text_unit_id=text_unit_analysis.text_unit.source_id,
                detection=detection,
                detected_language=text_unit_analysis.detected_language,
            )
            if not projected_detections:
                continue
            unit_has_projected_detection = True
            for source_id, projected_detection in projected_detections:
                cell_detections_by_source_id[source_id].append(projected_detection)

        if unit_has_projected_detection:
            overall_risk_score = max(
                overall_risk_score,
                text_unit_analysis.scan_result.risk_score,
            )

    scan_detections: list[ScanDetection] = []
    ordered_detections_by_source_id: dict[str, tuple[ScanDetection, ...]] = {}

    for context in source.document.ordered_cell_contexts:
        detections = cell_detections_by_source_id.get(context.source_id)
        if not detections:
            continue

        sorted_detections = sorted(
            detections,
            key=lambda detection: (detection.start, detection.end, detection.entity),
        )
        ordered_detections_by_source_id[context.source_id] = tuple(sorted_detections)
        scan_detections.extend(sorted_detections)

    return SourceAnalysis(
        scan_detections=tuple(scan_detections),
        overall_risk_score=overall_risk_score,
        detections_by_source_id=ordered_detections_by_source_id,
    )


def _build_xlsx_sanitization_plan(
    *,
    source: ExtractedSource[XlsxDocument],
    source_analysis: SourceAnalysis,
    profile: ScanProfile,
) -> SanitizationPlan:
    actions: list[SanitizationAction] = []
    for context in source.document.ordered_cell_contexts:
        detections = filter_detections_for_redaction(
            list(source_analysis.detections_by_source_id.get(context.source_id) or ()),
            profile,
        )
        if not detections:
            continue
        actions.append(
            SanitizationAction(
                source_id=context.source_id,
                detections=tuple(detections),
            )
        )
    return SanitizationPlan(actions=tuple(actions))


def _apply_xlsx_sanitization_plan(
    source: ExtractedSource[XlsxDocument],
    plan: SanitizationPlan,
) -> bytes:
    replacements = {
        action.source_id: _anonymize_text(
            source.document.cell_contexts[action.source_id].text,
            list(action.detections),
        )
        for action in plan.actions
        if action.source_id in source.document.cell_contexts
    }
    return render_xlsx_document(source.document, replacements)


def _to_batched_text_units(
    contexts: list[XlsxCellContext],
) -> tuple[list[TextUnit], SegmentMap]:
    text_units: list[TextUnit] = []
    segments_by_source_id: dict[str, list[TextSegment]] = {}
    batch_index = 0

    current_parts: list[str] = []
    current_segments: list[TextSegment] = []
    current_length = 0

    def flush_batch() -> None:
        nonlocal batch_index, current_parts, current_segments, current_length
        if not current_segments:
            return

        source_id = f"xlsx_batch:{batch_index}"
        batch_index += 1
        batch_text = "".join(current_parts)
        segments_by_source_id[source_id] = list(current_segments)
        text_units.append(
            TextUnit(
                text=batch_text,
                source_type="xlsx_cell",
                source_id=source_id,
                metadata={"xlsx_batch_cell_count": len(current_segments)},
            )
        )
        current_parts = []
        current_segments = []
        current_length = 0

    def push_single_cell_batch(context: XlsxCellContext) -> None:
        nonlocal batch_index
        source_id = f"xlsx_batch:{batch_index}"
        batch_index += 1
        cell_text = context.text
        segments_by_source_id[source_id] = [
            TextSegment(
                source_id=context.source_id,
                start=0,
                end=len(cell_text),
            )
        ]
        text_units.append(
            TextUnit(
                text=cell_text,
                source_type="xlsx_cell",
                source_id=source_id,
                metadata={"xlsx_batch_cell_count": 1},
            )
        )

    for context in contexts:
        cell_text = context.text
        if not cell_text.strip():
            continue

        cell_length = len(cell_text)
        batch_max_chars = _xlsx_cell_batch_max_chars()
        if not current_segments:
            if cell_length > batch_max_chars:
                push_single_cell_batch(context)
                continue

            current_parts = [cell_text]
            current_segments = [
                TextSegment(
                    source_id=context.source_id,
                    start=0,
                    end=cell_length,
                )
            ]
            current_length = cell_length
            continue

        separator_length = len(_XLSX_CELL_BATCH_SEPARATOR)
        candidate_length = current_length + separator_length + cell_length
        if candidate_length > batch_max_chars:
            flush_batch()
            if cell_length > batch_max_chars:
                push_single_cell_batch(context)
                continue

            current_parts = [cell_text]
            current_segments = [
                TextSegment(
                    source_id=context.source_id,
                    start=0,
                    end=cell_length,
                )
            ]
            current_length = cell_length
            continue

        span_start = current_length + separator_length
        span_end = span_start + cell_length
        current_parts.append(_XLSX_CELL_BATCH_SEPARATOR)
        current_parts.append(cell_text)
        current_segments.append(
            TextSegment(
                source_id=context.source_id,
                start=span_start,
                end=span_end,
            )
        )
        current_length = candidate_length

    flush_batch()
    return text_units, SegmentMap.from_segments(segments_by_source_id)


def _project_detection_to_cells(
    *,
    source: ExtractedSource[XlsxDocument],
    text_unit_id: str,
    detection: ScanDetection,
    detected_language: str,
) -> list[tuple[str, ScanDetection]]:
    projected: list[tuple[str, ScanDetection]] = []
    for span in source.segment_map.project_span(
        unit_id=text_unit_id,
        start=detection.start,
        end=detection.end,
    ):
        context = source.document.cell_contexts.get(span.segment.source_id)
        if context is None:
            continue

        projected_detection = detection.model_copy(deep=True)
        projected_detection.start = span.start
        projected_detection.end = span.end
        projected_detection.metadata = _build_cell_detection_metadata(
            base_metadata=projected_detection.metadata,
            context=context,
            detected_language=detected_language,
        )
        projected.append((span.segment.source_id, projected_detection))

    return projected


def _build_cell_detection_metadata(
    *,
    base_metadata: dict[str, Any] | None,
    context: XlsxCellContext,
    detected_language: str,
) -> dict[str, Any]:
    metadata = dict(base_metadata or {})
    source_metadata = {
        "sheet_xml_part": context.part_path,
        "cell": context.cell_ref,
    }
    metadata.update(source_metadata)
    metadata["source_metadata"] = source_metadata
    metadata["source_type"] = "xlsx_cell"
    metadata["source_id"] = context.source_id
    metadata["detected_language"] = detected_language
    return metadata


def _anonymize_text(text: str, detections: list[ScanDetection]) -> str:
    return default_anonymizer.anonymize(text, detections)
