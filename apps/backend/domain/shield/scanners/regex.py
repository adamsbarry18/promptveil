import re
import threading
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeoutError

from pydantic import Field

from core.logger import get_logger
from domain.shield.config import RegexConfig, get_shield_bundle
from domain.shield.core.concurrency import regex_inflight_semaphore
from domain.shield.core.utils import normalize_confusable_text

from .base import BaseScanner, BaseScannerConfig, ScanDetection, ScanResult

_PATTERN_LOG_PREVIEW_CHARS = 80
_REGEX_COMPILE_FLAGS = re.IGNORECASE | re.MULTILINE


def _cfg() -> RegexConfig:
    return get_shield_bundle().regex


def _regex_inflight() -> threading.BoundedSemaphore:
    return regex_inflight_semaphore()


class RegexScannerConfig(BaseScannerConfig):
    """Configuration for the regex scanner"""

    patterns: list[str] = Field(default_factory=list)


class RegexScanner(BaseScanner[RegexScannerConfig]):
    def __init__(self, config: RegexScannerConfig):
        super().__init__(config)
        self._logger = get_logger("shield.regex")
        self._compiled_patterns: list[tuple[str, re.Pattern[str]]] = []
        self._compile_patterns()

    @classmethod
    def default_config(cls) -> RegexScannerConfig:
        return RegexScannerConfig()

    def set_config(self, config: RegexScannerConfig) -> None:
        super().set_config(config)
        self._compile_patterns()

    def scan(self, prompt: str) -> ScanResult:
        scan_detections: list[ScanDetection] = []
        risk_score = 0.0
        normalized_prompt = normalize_confusable_text(prompt)
        should_scan_normalized = normalized_prompt != prompt and len(normalized_prompt) == len(prompt)
        seen: set[tuple[int, int, str]] = set()

        for pattern, compiled_pattern in self._compiled_patterns:
            for start, end in self._safe_finditer(compiled_pattern, prompt):
                key = (start, end, pattern)
                if key in seen:
                    continue
                seen.add(key)
                detection = ScanDetection(
                    start=start,
                    end=end,
                    entity="REGEX_MATCH",
                    score=1.0,
                    explanation=f"Matched regex pattern: {pattern}",
                    metadata={
                        "pattern": pattern,
                        "detection_pass": "primary",
                        "text": prompt[start:end],
                    },
                )
                scan_detections.append(detection)
                risk_score = max(risk_score, 1.0)

            if not should_scan_normalized:
                continue

            for start, end in self._safe_finditer(compiled_pattern, normalized_prompt):
                key = (start, end, pattern)
                if key in seen:
                    continue
                seen.add(key)
                detection = ScanDetection(
                    start=start,
                    end=end,
                    entity="REGEX_MATCH",
                    score=1.0,
                    explanation=f"Matched regex pattern after confusable normalization: {pattern}",
                    metadata={
                        "pattern": pattern,
                        "detection_pass": "confusable_normalized",
                        "text": normalized_prompt[start:end],
                    },
                )
                scan_detections.append(detection)
                risk_score = max(risk_score, 1.0)

        return ScanResult(
            scan_detections=scan_detections,
            is_valid=len(scan_detections) == 0,
            risk_score=risk_score,
        )

    def anonymize(self, prompt: str, scan_detections: list[ScanDetection]) -> str:
        return super().anonymize(prompt, scan_detections)

    def _safe_finditer(
        self,
        compiled: re.Pattern[str],
        text: str,
    ) -> list[tuple[int, int]]:
        """Run finditer with a timeout guard against catastrophic backtracking."""

        pattern_preview = _pattern_preview(compiled.pattern)
        regex = _cfg()
        semaphore = _regex_inflight()

        def _run() -> list[tuple[int, int]]:
            results: list[tuple[int, int]] = []
            for match in compiled.finditer(text):
                results.append((match.start(), match.end()))
                if len(results) >= regex.max_matches_per_pattern:
                    self._logger.warning(
                        "regex.scan_match_cap_reached: max_matches=%s pattern=%s",
                        regex.max_matches_per_pattern,
                        pattern_preview,
                    )
                    break
            return results

        if not semaphore.acquire(blocking=False):
            self._logger.warning(
                "regex.scan_capacity_exhausted: inflight_limit=%s pattern=%s",
                regex.max_inflight_regex_tasks,
                pattern_preview,
            )
            return []

        release_lock = threading.Lock()
        released = False

        def _release_once() -> None:
            nonlocal released
            with release_lock:
                if released:
                    return
                semaphore.release()
                released = True

        def _run_with_release() -> list[tuple[int, int]]:
            try:
                return _run()
            finally:
                _release_once()

        executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="regex_scan_")
        try:
            future = executor.submit(_run_with_release)
        except Exception:
            _release_once()
            executor.shutdown(wait=False, cancel_futures=True)
            self._logger.exception(
                "regex.scan_submit_failed: pattern=%s",
                pattern_preview,
            )
            return []
        try:
            return future.result(timeout=regex.match_timeout_seconds)
        except FutureTimeoutError:
            if future.cancel():
                _release_once()
            self._logger.warning(
                "regex.scan_timeout: timeout_seconds=%s pattern=%s",
                regex.match_timeout_seconds,
                pattern_preview,
            )
            return []
        except Exception:
            self._logger.exception("regex.scan_failed: pattern=%s", pattern_preview)
            return []
        finally:
            executor.shutdown(wait=False, cancel_futures=True)

    def _compile_patterns(self) -> None:
        compiled_patterns: list[tuple[str, re.Pattern[str]]] = []
        max_pattern_length = _cfg().max_pattern_length
        for raw_pattern in self.get_config().patterns:
            pattern = str(raw_pattern or "")
            if not pattern:
                continue
            if len(pattern) > max_pattern_length:
                self._logger.warning(
                    "regex.pattern_rejected: reason=too_long max_chars=%s length=%s",
                    max_pattern_length,
                    len(pattern),
                )
                continue
            try:
                compiled_patterns.append((pattern, re.compile(pattern, _REGEX_COMPILE_FLAGS)))
            except re.error as exc:
                self._logger.warning(
                    "regex.pattern_rejected: reason=invalid pattern=%s error=%s",
                    _pattern_preview(pattern),
                    exc,
                )

        self._compiled_patterns = compiled_patterns


def _pattern_preview(pattern: str) -> str:
    if len(pattern) <= _PATTERN_LOG_PREVIEW_CHARS:
        return pattern
    return f"{pattern[:_PATTERN_LOG_PREVIEW_CHARS]}..."
