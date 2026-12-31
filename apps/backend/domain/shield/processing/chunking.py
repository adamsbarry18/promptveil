"""
Text chunking for large input support.

Splits large text into overlapping chunks so that NER models and scanners
can process inputs of any size without memory/accuracy degradation.

Detections from overlapping regions are deduplicated by keeping the
highest-score match for each effective policy match key.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass

from core.json_types import JsonObject, JsonValue
from domain.shield.config import get_shield_bundle
from domain.shield.scanners.base import ScanDetection, ScanResult

_PARAGRAPH_BOUNDARY = re.compile(r"\n\n+")
_SENTENCE_BOUNDARY = re.compile(r"(?<=[.!?])\s+")
_LINE_BOUNDARY = re.compile(r"\n")
_WORD_BOUNDARY = re.compile(r"\s+")
_POLICY_METADATA_KEYS = ("pattern", "banned_word")


@dataclass(frozen=True)
class TextChunk:
    """A slice of a larger text with its offset in the original."""

    text: str
    offset: int


def chunk_text(
    text: str,
    *,
    max_chunk_size: int | None = None,
    overlap: int | None = None,
) -> list[TextChunk]:
    """
    Split *text* into overlapping chunks for scanning.

    Returns a single-element list when the text already fits.
    Splits prefer paragraph > sentence > line > word boundaries
    so that entities are unlikely to be cut in the middle.
    """
    chunking = get_shield_bundle().chunking
    resolved_max_chunk_size = (
        chunking.default_chunk_size if max_chunk_size is None else max_chunk_size
    )
    resolved_overlap = chunking.default_chunk_overlap if overlap is None else overlap
    if resolved_max_chunk_size < chunking.min_chunk_size:
        resolved_max_chunk_size = chunking.min_chunk_size
    resolved_overlap = min(resolved_overlap, resolved_max_chunk_size // 2)

    if len(text) <= resolved_max_chunk_size:
        return [TextChunk(text=text, offset=0)]

    chunks: list[TextChunk] = []
    start = 0

    while start < len(text):
        end = min(start + resolved_max_chunk_size, len(text))

        if end < len(text):
            boundary = _find_split_boundary(text, start, end, min_chunk_size=chunking.min_chunk_size)
            if boundary is not None and boundary > start:
                end = boundary

        chunks.append(TextChunk(text=text[start:end], offset=start))

        if end >= len(text):
            break

        next_start = max(end - resolved_overlap, start + 1)
        if next_start <= start:
            next_start = start + 1
        start = next_start

    return chunks


def _find_split_boundary(
    text: str,
    start: int,
    end: int,
    *,
    min_chunk_size: int,
) -> int | None:
    """Find the best split point near *end*, preferring natural boundaries."""
    search_start = max(start + min_chunk_size, end - 400)
    region = text[search_start:end]

    for pattern in (_PARAGRAPH_BOUNDARY, _SENTENCE_BOUNDARY, _LINE_BOUNDARY, _WORD_BOUNDARY):
        best: re.Match[str] | None = None
        for match in pattern.finditer(region):
            best = match
        if best is not None:
            return search_start + best.end()

    return None


def adjust_detections_for_chunk(
    detections: list[ScanDetection],
    chunk_offset: int,
) -> list[ScanDetection]:
    """Shift detection offsets from chunk-local to original-text coordinates."""
    if chunk_offset == 0:
        return detections

    adjusted: list[ScanDetection] = []
    for detection in detections:
        clone = detection.model_copy(deep=True)
        clone.start = detection.start + chunk_offset
        clone.end = detection.end + chunk_offset
        adjusted.append(clone)
    return adjusted


def _policy_metadata_key(metadata: Mapping[str, object] | None) -> tuple[tuple[str, str], ...]:
    """
    Build a stable metadata key for policy-relevant deduplication.

    Detections at the same span/entity may still represent different policy
    matches (for example different regex patterns), so those keys must remain
    distinct after chunk merge.
    """
    if not metadata:
        return ()

    key_items: list[tuple[str, str]] = []
    for key in _POLICY_METADATA_KEYS:
        value = metadata.get(key)
        if value is None:
            continue
        key_items.append((key, str(value)))
    return tuple(key_items)


def _diagnostics_for_chunk(result: ScanResult, chunk: TextChunk) -> JsonObject | None:
    if result.diagnostics is None:
        return None
    return {
        "chunk": {
            "offset": chunk.offset,
            "text_length": len(chunk.text),
        },
        "diagnostics": deepcopy(result.diagnostics),
    }


def _merge_chunk_diagnostics(
    chunk_results: list[tuple[TextChunk, ScanResult]],
    *,
    final_detection_count: int,
) -> JsonObject | None:
    chunk_diagnostics: list[JsonValue] = [
        chunk_diag
        for chunk, result in chunk_results
        if (chunk_diag := _diagnostics_for_chunk(result, chunk)) is not None
    ]
    if not chunk_diagnostics:
        return None
    return {
        "chunking": {
            "chunk_count": len(chunk_results),
            "diagnostic_chunk_count": len(chunk_diagnostics),
            "final_detection_count": final_detection_count,
        },
        "chunks": chunk_diagnostics,
    }


def merge_chunk_scan_results(
    chunk_results: list[tuple[TextChunk, ScanResult]],
) -> ScanResult:
    """
    Merge scan results from multiple chunks into a single result.

    Detections from overlapping regions are deduplicated: for each
    (start, end, entity, policy_metadata_key) tuple the highest-score
    detection wins.
    """
    if not chunk_results:
        return ScanResult(scan_detections=[], is_valid=True, risk_score=0.0)

    if len(chunk_results) == 1:
        chunk, result = chunk_results[0]
        if chunk.offset == 0:
            return result
        adjusted = adjust_detections_for_chunk(result.scan_detections, chunk.offset)
        return ScanResult(
            scan_detections=adjusted,
            is_valid=len(adjusted) == 0,
            risk_score=result.risk_score,
            diagnostics=_merge_chunk_diagnostics(
                chunk_results,
                final_detection_count=len(adjusted),
            ),
        )

    best: dict[tuple[int, int, str, tuple[tuple[str, str], ...]], ScanDetection] = {}
    max_risk = 0.0

    for chunk, result in chunk_results:
        max_risk = max(max_risk, result.risk_score)
        adjusted = adjust_detections_for_chunk(result.scan_detections, chunk.offset)
        for detection in adjusted:
            key = (
                detection.start,
                detection.end,
                detection.entity,
                _policy_metadata_key(detection.metadata),
            )
            existing = best.get(key)
            if existing is None or detection.score > existing.score:
                best[key] = detection

    merged = sorted(best.values(), key=lambda d: (d.start, d.end))
    return ScanResult(
        scan_detections=merged,
        is_valid=len(merged) == 0,
        risk_score=max_risk,
        diagnostics=_merge_chunk_diagnostics(
            chunk_results,
            final_detection_count=len(merged),
        ),
    )
