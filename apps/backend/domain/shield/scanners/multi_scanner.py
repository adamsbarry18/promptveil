"""Multi-scanner that wraps and manages multiple scanners"""

from collections.abc import Sequence
from typing import Protocol

from core.json_types import JsonObject, JsonValue
from core.logger import get_logger
from domain.shield.processing.anonymizers import detection_normalizer

from .base import BaseScanner, BaseScannerConfig, ScanDetection, ScanResult


class ScannerLike(Protocol):
    def scan(self, prompt: str) -> ScanResult: ...


class MultiScannerConfig(BaseScannerConfig):
    """Empty configuration for multi-scanner (scanners passed directly to __init__)"""

    pass


class MultiScanner(BaseScanner[MultiScannerConfig]):
    """
    Multi-scanner that manages multiple scanners and merges their results.
    Inherits from BaseScanner to maintain consistent interface.

    Scanner instances are passed directly to __init__ (not via config) since
    they cannot be serialized by Pydantic.
    """

    def __init__(self, scanners: Sequence[ScannerLike], config: MultiScannerConfig | None = None):
        """
        Initialize MultiScanner with scanner instances.

        Args:
            scanners: List of scanner instances to run
            config: Optional config (empty; kept for BaseScanner interface consistency)
        """
        super().__init__(config)
        self.scanners = list(scanners)
        self._logger = get_logger("shield.multi_scanner")

    @classmethod
    def default_config(cls) -> MultiScannerConfig:
        return MultiScannerConfig()

    def scan(self, prompt: str) -> ScanResult:
        """Run all scanners and merge results"""
        all_detections: list[ScanDetection] = []
        max_risk_score = 0.0
        scanner_diagnostics: list[JsonValue] = []

        # Run all scanners
        for scanner in self.scanners:
            result = scanner.scan(prompt)
            all_detections.extend(result.scan_detections)
            max_risk_score = max(max_risk_score, result.risk_score)
            if result.diagnostics:
                scanner_diagnostics.append(
                    {
                        "scanner": scanner.__class__.__name__,
                        "diagnostics": result.diagnostics,
                    }
                )

        # Sort detections by position for consistent processing
        all_detections.sort(key=lambda d: d.start)

        # Merge overlapping detections
        overlap_merged = detection_normalizer.merge_overlaps(all_detections)
        merged_detections = detection_normalizer.filter_placeholders(prompt, overlap_merged)
        diagnostics: JsonObject | None = None
        if scanner_diagnostics:
            diagnostics = {
                "multi_scanner": {
                    "scanner_count": len(self.scanners),
                    "raw_detection_count": len(all_detections),
                    "after_overlap_merge_count": len(overlap_merged),
                    "final_detection_count": len(merged_detections),
                },
                "scanners": scanner_diagnostics,
            }

        return ScanResult(
            is_valid=len(merged_detections) == 0,
            scan_detections=merged_detections,
            risk_score=max_risk_score,
            diagnostics=diagnostics,
        )

    def anonymize(self, prompt: str, scan_detections: list[ScanDetection]) -> str:
        """
        Anonymize prompt using merged detections.

        Uses deterministic left-to-right reconstruction to preserve stable offsets
        while avoiding placeholder double wrapping.
        """
        return super().anonymize(prompt, scan_detections)

    def _merge_overlapping_detections(self, detections: list[ScanDetection]) -> list[ScanDetection]:
        """
        Merge overlapping detections to avoid double-anonymization.

        Strategy:
        - Sort by start position, then by length (descending)
        - For overlapping detections, prefer higher-priority entity families
          (structured identifiers > generic PERSON/LOCATION)
        - If priority is equal, keep the one with higher score
        - If scores are equal, keep the longer one

        Example:
        - Detection 1: "john@example.com" (0-16) entity=EMAIL, score=0.95
        - Detection 2: "example.com" (5-16) entity=DOMAIN, score=0.85
        -> Keep Detection 1 (higher score, longer)
        """
        return detection_normalizer.merge_overlaps(detections)

    def _remove_placeholder_detections(
        self,
        prompt: str,
        detections: list[ScanDetection],
        *,
        placeholder_spans: list[tuple[int, int]] | None = None,
    ) -> list[ScanDetection]:
        _ = placeholder_spans
        return detection_normalizer.normalize(prompt, detections)

    def _placeholder_spans(self, prompt: str) -> list[tuple[int, int]]:
        from domain.shield.processing.anonymizers import PLACEHOLDER_PATTERN

        return [(match.start(), match.end()) for match in PLACEHOLDER_PATTERN.finditer(prompt)]

    def _overlaps_spans(self, start: int, end: int, spans: list[tuple[int, int]]) -> bool:
        for span_start, span_end in spans:
            if end <= span_start or start >= span_end:
                continue
            return True
        return False

    def _detection_priority(self, detection: ScanDetection) -> int:
        return detection_normalizer.priority(detection)
