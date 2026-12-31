from collections import Counter
from enum import StrEnum
from logging import DEBUG
from typing import Any

from presidio_analyzer import RecognizerResult
from pydantic import Field

from core.logger import get_logger
from domain.shield.config import get_shield_bundle
from domain.shield.contract import ENTITY_VALID_LANGUAGES
from domain.shield.core.logging_context import scan_debug_logs_enabled
from domain.shield.scanners.base import BaseScanner, BaseScannerConfig, ScanDetection, ScanResult
from domain.shield.scanners.entity_calibration import (
    begin_calibration_scan,
    end_calibration_scan,
)
from domain.shield.scanners.entity_pipeline import EntityScanPipeline
from domain.shield.scanners.entity_policy import EntityScanPolicy
from domain.shield.scanners.entity_resources import (
    EntityScannerResources,
    EntityScannerResourcesLike,
)

__all__ = [
    "EntityLanguage",
    "EntityScanner",
    "EntityScannerConfig",
    "EntityScannerResources",
    "EntityScannerResourcesLike",
]


class EntityLanguage(StrEnum):
    """Supported entity scanner languages"""

    AUTO = "auto"
    EN = "en"
    FR = "fr"


class EntityScannerConfig(BaseScannerConfig):
    """Configuration for the entity scanner"""

    entities: list[str] = Field(default_factory=list)
    language: EntityLanguage = Field(default=EntityLanguage.AUTO)
    entity_thresholds: dict[str, float] = Field(default_factory=dict)
    source_type: str = Field(default="prompt")


class EntityScanner(BaseScanner[EntityScannerConfig]):
    def __init__(
        self,
        config: EntityScannerConfig | None = None,
        *,
        resources: EntityScannerResourcesLike,
        pipeline: EntityScanPipeline | None = None,
        policy: EntityScanPolicy | None = None,
    ) -> None:
        super().__init__(config)

        if (
            self._config.language not in ENTITY_VALID_LANGUAGES
            and self._config.language != EntityLanguage.AUTO
        ):
            raise ValueError(
                f"Invalid language: {self._config.language}, valid languages: {ENTITY_VALID_LANGUAGES}"
            )

        self._logger = get_logger("shield.entity")
        self._resources = resources
        self._recognizer_registry = self._resources.recognizer_registry
        self._nlp_engine = self._resources.nlp_engine
        self._analyzer = self._resources.analyzer
        self._detailed_debug_logs = get_shield_bundle().entity.debug.detailed
        self._policy = policy or EntityScanPolicy(self._config)
        self._pipeline = pipeline or EntityScanPipeline(
            config=self._config,
            analyzer=self._analyzer,
            policy=self._policy,
        )

    @property
    def resources(self) -> EntityScannerResourcesLike:
        """Expose shared resources (e.g. for tests asserting reuse)."""
        return self._resources

    @classmethod
    def default_config(cls) -> EntityScannerConfig:
        return EntityScannerConfig()

    def scan(self, prompt: str) -> ScanResult:
        calibration_token = begin_calibration_scan()
        try:
            placeholder_spans = self._policy.placeholder_spans(prompt)
            scan_languages, primary_language = self._policy.resolve_scan_languages(prompt)
            pipeline_result = self._pipeline.scan(
                prompt=prompt,
                scan_languages=scan_languages,
                primary_language=primary_language,
                placeholder_spans=placeholder_spans,
            )
            self._log_detected_entities(pipeline_result.analyzer_results)
            return self._build_scan_result(
                pipeline_result.analyzer_results,
                prompt=prompt,
                diagnostics=pipeline_result.diagnostics,
            )
        finally:
            end_calibration_scan(calibration_token)

    def _log_detected_entities(self, analyzer_results: list[RecognizerResult]) -> None:
        if not scan_debug_logs_enabled():
            return
        if not self._logger.isEnabledFor(DEBUG):
            return
        if not analyzer_results:
            self._logger.debug("entity.scan_summary: total=0")
            return

        entity_counts: Counter[str] = Counter()
        recognizer_counts: Counter[str] = Counter()
        language_counts: Counter[str] = Counter()

        for result in analyzer_results:
            metadata = result.recognition_metadata or {}
            entity_counts[str(result.entity_type)] += 1
            recognizer_counts[str(metadata.get("recognizer_name") or "unknown")] += 1
            language_counts[str(metadata.get("analyzer_language") or "unknown")] += 1

        self._logger.debug(
            "entity.scan_summary: total=%s entities=%s recognizers=%s languages=%s",
            len(analyzer_results),
            dict(sorted(entity_counts.items())),
            dict(sorted(recognizer_counts.items())),
            dict(sorted(language_counts.items())),
        )

        if not self._detailed_debug_logs:
            return

        for index, result in enumerate(analyzer_results):
            max_detailed_debug_logs = get_shield_bundle().entity.debug.max_detailed_debug_logs
            if index >= max_detailed_debug_logs:
                self._logger.debug(
                    "entity.scan_detail_truncated: shown=%s total=%s",
                    max_detailed_debug_logs,
                    len(analyzer_results),
                )
                break
            metadata = result.recognition_metadata or {}
            threshold_used = self._policy.threshold_for_entity(result.entity_type)
            self._logger.debug(
                (
                    "entity.scan_detail: entity=%s score=%s threshold_used=%s "
                    "analyzer_language=%s recognizer=%s"
                ),
                result.entity_type,
                result.score,
                threshold_used,
                metadata.get("analyzer_language"),
                metadata.get("recognizer_name"),
            )

    def _build_scan_result(
        self,
        analyzer_results: list[RecognizerResult],
        *,
        prompt: str,
        diagnostics: dict[str, Any] | None = None,
    ) -> ScanResult:
        risk_score = (
            max(float(result.score or 0.0) for result in analyzer_results) if analyzer_results else 0.0
        )
        return ScanResult(
            is_valid=len(analyzer_results) == 0,
            risk_score=risk_score,
            scan_detections=self._build_scan_detections(analyzer_results, prompt=prompt),
            diagnostics=diagnostics,
        )

    def anonymize(self, prompt: str, scan_detections: list[ScanDetection]) -> str:
        return super().anonymize(prompt, scan_detections)

    def _build_scan_detections(
        self,
        analyzer_results: list[RecognizerResult],
        *,
        prompt: str,
    ) -> list[ScanDetection]:
        detections: list[ScanDetection] = []
        for analyzer_result in analyzer_results:
            metadata = dict(analyzer_result.recognition_metadata or {})
            start = int(analyzer_result.start)
            end = int(analyzer_result.end)
            if "text" not in metadata and 0 <= start < end <= len(prompt):
                metadata["text"] = prompt[start:end]
            detections.append(
                ScanDetection(
                    start=start,
                    end=end,
                    entity=analyzer_result.entity_type,
                    score=analyzer_result.score,
                    explanation=(
                        analyzer_result.analysis_explanation.textual_explanation
                        if analyzer_result.analysis_explanation
                        else None
                    ),
                    metadata=metadata or None,
                )
            )
        return detections
