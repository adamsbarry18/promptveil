from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, Protocol, TypeGuard

from presidio_analyzer import AnalyzerEngine, RecognizerResult


class EntityPipelinePolicy(Protocol):
    """Domain policy used by the entity scan pipeline.

    The pipeline owns orchestration. The policy owns tunable decisions such as
    thresholds, plausibility, and source-specific validators.
    """

    def threshold_floor_for_entities(self, entities: list[str]) -> float: ...

    def threshold_for_entity(self, entity_type: str) -> float: ...

    def score_for_thresholding(
        self,
        result: RecognizerResult,
        *,
        language: str | None = None,
    ) -> float: ...

    def is_better_result(
        self,
        *,
        candidate: RecognizerResult,
        existing: RecognizerResult,
        primary_language: str,
    ) -> bool: ...

    def overlaps_placeholder(
        self,
        start: int,
        end: int,
        placeholder_spans: list[tuple[int, int]],
    ) -> bool: ...

    def plausibility_drop_reason(
        self,
        source_text: str,
        result: RecognizerResult,
    ) -> str | None: ...


class RegistrySupportedEntitiesLike(Protocol):
    def get_supported_entities(self, *, languages: list[str]) -> Iterable[str]: ...


class AnalyzerSupportedEntitiesLike(Protocol):
    def get_supported_entities(self, *, language: str) -> Iterable[str]: ...


def _has_registry_supported_entities(value: object) -> TypeGuard[RegistrySupportedEntitiesLike]:
    return callable(getattr(value, "get_supported_entities", None))


def _has_analyzer_supported_entities(value: object) -> TypeGuard[AnalyzerSupportedEntitiesLike]:
    return callable(getattr(value, "get_supported_entities", None))


@dataclass(frozen=True)
class EntityScanPipelineResult:
    analyzer_results: list[RecognizerResult]
    diagnostics: dict[str, Any]


class EntityScanPipeline:
    """Entity scan use case: execute analyzers and reduce results."""

    def __init__(
        self,
        *,
        config: Any,
        analyzer: AnalyzerEngine,
        policy: EntityPipelinePolicy,
    ) -> None:
        self._config = config
        self._analyzer = analyzer
        self._policy = policy
        self._supported_entities_cache: dict[tuple[int, str], frozenset[str] | None] = {}

    def scan(
        self,
        *,
        prompt: str,
        scan_languages: list[str],
        primary_language: str,
        placeholder_spans: list[tuple[int, int]],
    ) -> EntityScanPipelineResult:
        diagnostics = self._new_diagnostics(
            prompt=prompt,
            scan_languages=scan_languages,
            primary_language=primary_language,
        )
        deduplicated_results: dict[tuple[int, int, str], RecognizerResult] = {}

        primary_results = self._analyze_with_languages(
            text=prompt,
            entities=self._config.entities,
            scan_languages=scan_languages,
            primary_language=primary_language,
            diagnostics=diagnostics,
        )
        self._merge_results(
            deduplicated_results=deduplicated_results,
            analyzer_results=primary_results,
            primary_language=primary_language,
            source_text=prompt,
            placeholder_spans=placeholder_spans,
            diagnostics=diagnostics,
        )

        analyzer_results = self._sort_results(deduplicated_results)
        entity_diagnostics = diagnostics["entity_pipeline"]
        entity_diagnostics["final_detection_count"] = len(analyzer_results)
        entity_diagnostics["final_detections"] = [
            self._result_event(prompt, result, outcome="final") for result in analyzer_results
        ]
        return EntityScanPipelineResult(
            analyzer_results=analyzer_results,
            diagnostics=diagnostics,
        )

    def _new_diagnostics(
        self,
        *,
        prompt: str,
        scan_languages: list[str],
        primary_language: str,
    ) -> dict[str, Any]:
        return {
            "entity_pipeline": {
                "source_type": str(self._config.source_type or ""),
                "text_length": len(prompt),
                "scan_languages": list(scan_languages),
                "primary_language": primary_language,
                "analysis": [],
                "merge": [],
                "final_detection_count": 0,
                "final_detections": [],
            }
        }

    def _append_diag(
        self,
        diagnostics: dict[str, Any] | None,
        key: str,
        event: dict[str, Any],
    ) -> None:
        if diagnostics is None:
            return
        pipeline = diagnostics.get("entity_pipeline")
        if not isinstance(pipeline, dict):
            return
        bucket = pipeline.setdefault(key, [])
        if isinstance(bucket, list):
            bucket.append(event)

    def _result_event(
        self,
        source_text: str,
        result: RecognizerResult,
        *,
        outcome: str,
        reason: str | None = None,
        span_offset: int = 0,
        threshold: float | None = None,
    ) -> dict[str, Any]:
        start = int(result.start) + span_offset
        end = int(result.end) + span_offset
        metadata = result.recognition_metadata or {}
        event: dict[str, Any] = {
            "entity": str(result.entity_type),
            "start": start,
            "end": end,
            "score": float(result.score or 0.0),
            "outcome": outcome,
            "recognizer_name": str(metadata.get("recognizer_name") or "unknown"),
            "analyzer_language": str(metadata.get("analyzer_language") or "unknown"),
        }
        if 0 <= start < end <= len(source_text):
            event["text"] = source_text[start:end]
        if reason:
            event["reason"] = reason
        if threshold is not None:
            event["threshold"] = threshold
        return event

    def _analyze_with_languages(
        self,
        *,
        text: str,
        entities: list[str],
        scan_languages: list[str],
        primary_language: str,
        diagnostics: dict[str, Any] | None = None,
    ) -> list[RecognizerResult]:
        if not entities:
            return []

        deduplicated_results: dict[tuple[int, int, str], RecognizerResult] = {}
        for scan_language in scan_languages:
            entities_for_language, unsupported_entities = self._entities_supported_by_analyzer(
                analyzer=self._analyzer,
                entities=entities,
                language=scan_language,
            )
            analysis_event: dict[str, Any] = {
                "analyzer_language": scan_language,
                "requested_entities": list(entities),
                "unsupported_entities": unsupported_entities,
                "raw_count": 0,
                "filtered_count": 0,
                "results": [],
            }
            if not entities_for_language:
                analysis_event["floor_threshold"] = None
                analysis_event["deduplicated_count"] = len(deduplicated_results)
                analysis_event["skip_reason"] = "no_supported_entities"
                self._append_diag(diagnostics, "analysis", analysis_event)
                continue

            floor_threshold = self._policy.threshold_floor_for_entities(entities_for_language)
            analyzer_results = self._analyzer.analyze(
                text=text,
                entities=entities_for_language,
                language=scan_language,
                score_threshold=floor_threshold,
            )
            # Annotate language before thresholding so calibrated lookup keys
            # (recognizer:language) resolve correctly.
            self._annotate_detection_language(analyzer_results, scan_language)
            filtered_for_language = self._filter_results_by_thresholds(
                analyzer_results,
                language=scan_language,
            )
            analysis_event["floor_threshold"] = floor_threshold
            analysis_event["raw_count"] = len(analyzer_results)
            analysis_event["filtered_count"] = len(filtered_for_language)
            for result in analyzer_results:
                threshold = self._policy.threshold_for_entity(str(result.entity_type))
                effective_score = self._policy.score_for_thresholding(
                    result,
                    language=scan_language,
                )
                outcome = (
                    "kept_after_threshold"
                    if effective_score >= threshold
                    else "filtered_out_by_threshold"
                )
                reason = None if outcome == "kept_after_threshold" else "below_entity_threshold"
                analysis_event["results"].append(
                    self._result_event(
                        text,
                        result,
                        outcome=outcome,
                        reason=reason,
                        threshold=threshold,
                    )
                )

            for result in filtered_for_language:
                key = (int(result.start), int(result.end), str(result.entity_type))
                existing = deduplicated_results.get(key)
                if existing is None or self._policy.is_better_result(
                    candidate=result,
                    existing=existing,
                    primary_language=primary_language,
                ):
                    deduplicated_results[key] = result
            analysis_event["deduplicated_count"] = len(deduplicated_results)
            self._append_diag(diagnostics, "analysis", analysis_event)

        return list(deduplicated_results.values())

    def _entities_supported_by_analyzer(
        self,
        *,
        analyzer: AnalyzerEngine,
        entities: list[str],
        language: str,
    ) -> tuple[list[str], list[str]]:
        supported_entities = self._supported_entities_for_language(analyzer, language)
        if supported_entities is None:
            return list(entities), []

        entities_for_language = [entity for entity in entities if entity in supported_entities]
        unsupported_entities = [
            entity for entity in entities if entity not in supported_entities
        ]
        return entities_for_language, unsupported_entities

    def _supported_entities_for_language(
        self,
        analyzer: AnalyzerEngine,
        language: str,
    ) -> frozenset[str] | None:
        cache_key = (id(analyzer), language)
        if cache_key in self._supported_entities_cache:
            return self._supported_entities_cache[cache_key]

        try:
            supported_entities = self._load_supported_entities_for_language(analyzer, language)
        except (TypeError, ValueError):
            supported_entities = None

        self._supported_entities_cache[cache_key] = supported_entities
        return supported_entities

    @staticmethod
    def _load_supported_entities_for_language(
        analyzer: AnalyzerEngine,
        language: str,
    ) -> frozenset[str] | None:
        registry = getattr(analyzer, "registry", None)
        if _has_registry_supported_entities(registry):
            return frozenset(
                str(entity)
                for entity in registry.get_supported_entities(languages=[language])
            )

        if _has_analyzer_supported_entities(analyzer):
            return frozenset(
                str(entity) for entity in analyzer.get_supported_entities(language=language)
            )

        return None

    def _filter_results_by_thresholds(
        self,
        analyzer_results: list[RecognizerResult],
        *,
        language: str | None = None,
    ) -> list[RecognizerResult]:
        return [
            result
            for result in analyzer_results
            if self._policy.score_for_thresholding(result, language=language)
            >= self._policy.threshold_for_entity(result.entity_type)
        ]

    def _merge_results(
        self,
        *,
        deduplicated_results: dict[tuple[int, int, str], RecognizerResult],
        analyzer_results: list[RecognizerResult],
        primary_language: str,
        source_text: str,
        placeholder_spans: list[tuple[int, int]],
        diagnostics: dict[str, Any] | None = None,
    ) -> None:
        for result in analyzer_results:
            start = int(result.start)
            end = int(result.end)
            if start < 0 or end <= start or end > len(source_text):
                self._append_merge_drop(diagnostics, source_text, result, "invalid_span")
                continue
            if self._policy.overlaps_placeholder(start, end, placeholder_spans):
                self._append_merge_drop(diagnostics, source_text, result, "placeholder")
                continue
            drop_reason = self._policy.plausibility_drop_reason(source_text, result)
            if drop_reason is not None:
                self._append_merge_drop(diagnostics, source_text, result, drop_reason)
                continue

            key = (start, end, str(result.entity_type))
            existing = deduplicated_results.get(key)
            if existing is None:
                deduplicated_results[key] = result
                self._append_merge_keep(diagnostics, source_text, result, "inserted")
            elif self._policy.is_better_result(
                candidate=result,
                existing=existing,
                primary_language=primary_language,
            ):
                deduplicated_results[key] = result
                self._append_merge_keep(diagnostics, source_text, result, "replaced_lower_quality")
            else:
                self._append_merge_drop(diagnostics, source_text, result, "ignored_lower_quality")

    def _append_merge_drop(
        self,
        diagnostics: dict[str, Any] | None,
        source_text: str,
        result: RecognizerResult,
        reason: str,
    ) -> None:
        self._append_diag(
            diagnostics,
            "merge",
            self._result_event(source_text, result, outcome="dropped", reason=reason),
        )

    def _append_merge_keep(
        self,
        diagnostics: dict[str, Any] | None,
        source_text: str,
        result: RecognizerResult,
        reason: str,
    ) -> None:
        self._append_diag(
            diagnostics,
            "merge",
            self._result_event(source_text, result, outcome="kept", reason=reason),
        )

    @staticmethod
    def _annotate_detection_language(
        analyzer_results: list[RecognizerResult],
        scan_language: str,
    ) -> None:
        for result in analyzer_results:
            metadata = dict(result.recognition_metadata or {})
            metadata["analyzer_language"] = scan_language
            result.recognition_metadata = metadata

    @staticmethod
    def _sort_results(
        deduplicated_results: dict[tuple[int, int, str], RecognizerResult],
    ) -> list[RecognizerResult]:
        return sorted(
            deduplicated_results.values(),
            key=lambda result: (result.start, result.end, -float(result.score or 0.0)),
        )
