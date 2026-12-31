from __future__ import annotations

from typing import Any

from presidio_analyzer import RecognizerResult

from domain.shield.core.utils import detect_language_with_confidence
from domain.shield.scanners.entity_calibration import calibration_artifact
from domain.shield.scanners.entity_guards import (
    overlaps_placeholder as spans_overlap_placeholder,
)
from domain.shield.scanners.entity_guards import (
    placeholder_spans as compute_placeholder_spans,
)
from domain.shield.scanners.entity_guards import (
    plausibility_drop_reason as compute_plausibility_drop_reason,
)


class EntityScanPolicy:
    """Tunable decisions for entity scanning: thresholds, ranking, plausibility."""

    def __init__(self, config: Any) -> None:
        self._config = config

    def resolve_scan_languages(self, prompt: str) -> tuple[list[str], str]:
        configured_language = str(self._config.language)
        if configured_language != "auto":
            return [configured_language], configured_language

        primary_language, _confidence = detect_language_with_confidence(prompt)
        return [primary_language], primary_language

    def threshold_for_entity(self, entity_type: str) -> float:
        from domain.shield.calibration.apply import threshold_for

        overrides = self._config.entity_thresholds or {}
        if entity_type in overrides:
            return float(overrides[entity_type])
        return threshold_for(calibration_artifact(), entity_type)

    def score_for_thresholding(
        self,
        result: RecognizerResult,
        *,
        language: str | None = None,
    ) -> float:
        """Calibrated P(TP) for threshold comparison."""
        from domain.shield.calibration.apply import calibrate_score

        raw = float(result.score or 0.0)
        artifact = calibration_artifact()
        metadata = result.recognition_metadata or {}
        recognizer = str(metadata.get("recognizer_name") or "unknown")
        detected_language = language or str(metadata.get("analyzer_language") or "")
        return calibrate_score(
            artifact,
            raw_score=raw,
            recognizer=recognizer,
            language=detected_language or None,
        )

    def threshold_floor_for_entities(self, entities: list[str]) -> float:
        # Presidio filters on raw scores; we threshold on calibrated P(TP) after
        # the analyzer returns. Keep every candidate through Presidio.
        _ = entities
        return 0.0

    def placeholder_spans(self, text: str) -> list[tuple[int, int]]:
        return compute_placeholder_spans(text)

    def overlaps_placeholder(
        self,
        start: int,
        end: int,
        placeholder_spans: list[tuple[int, int]],
    ) -> bool:
        return spans_overlap_placeholder(start, end, placeholder_spans)

    def plausibility_drop_reason(
        self,
        source_text: str,
        result: RecognizerResult,
    ) -> str | None:
        return compute_plausibility_drop_reason(source_text, result)

    def is_better_result(
        self,
        *,
        candidate: RecognizerResult,
        existing: RecognizerResult,
        primary_language: str,
    ) -> bool:
        candidate_score = float(candidate.score or 0.0)
        existing_score = float(existing.score or 0.0)
        if candidate_score != existing_score:
            return candidate_score > existing_score

        candidate_metadata = candidate.recognition_metadata or {}
        existing_metadata = existing.recognition_metadata or {}
        candidate_language = candidate_metadata.get("analyzer_language")
        existing_language = existing_metadata.get("analyzer_language")
        if candidate_language != existing_language:
            return candidate_language == primary_language

        candidate_span = int(candidate.end) - int(candidate.start)
        existing_span = int(existing.end) - int(existing.start)
        return candidate_span > existing_span
