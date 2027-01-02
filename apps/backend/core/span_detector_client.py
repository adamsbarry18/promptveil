"""Span detector wiring: optional in-process ONNX Privacy Filter with built-in rule fallback."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Final, Protocol

from core.logger import get_logger
from core.settings import settings
from domain.shield.engines.privacy_filter.types import PrivacyFilterSettings, RawDetectedSpan
from domain.shield.scanners.privacy_filter_typer import (
    PRIVACY_FILTER_REQUEST_LABELS,
    type_privacy_filter_label,
)
from domain.shield.scanners.span_detector import (
    DetectedSpan,
    DetectorHealth,
    SpanDetector,
    SpanDetectorError,
)
from domain.shield.validators import ip_address_ok, phone_ok

logger = get_logger("privaprompt.span_detector")


class OnnxEngineProtocol(Protocol):
    """Minimal surface implemented by ``PrivacyFilterEngine`` (and test stubs)."""

    model_name: str
    model_revision: str

    def detect(
        self,
        texts: list[str],
        labels: list[str],
        threshold: float,
    ) -> list[list[RawDetectedSpan]]: ...

    def close(self) -> None: ...


@dataclass(frozen=True)
class _RuleSpec:
    label: str
    pattern: re.Pattern[str]
    score: float
    group: int = 0
    validator: Callable[[str], bool] | None = None


_BUILTIN_SPAN_RULES: Final[tuple[_RuleSpec, ...]] = (
    # Secrets & API keys
    _RuleSpec("SECRET", re.compile(r"\bAKIA[0-9A-Z]{16}\b"), 0.99),
    _RuleSpec("SECRET", re.compile(r"\bsk-(?:proj-|ant-|live-|test-)?[A-Za-z0-9_-]{20,}\b"), 0.98),
    _RuleSpec(
        "SECRET",
        re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}\b|\bgithub_pat_[A-Za-z0-9_]{30,}\b"),
        0.99,
    ),
    _RuleSpec("SECRET", re.compile(r"\bglpat-[A-Za-z0-9_-]{20,}\b"), 0.98),
    _RuleSpec("SECRET", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"), 0.98),
    _RuleSpec("SECRET", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"), 0.98),
    _RuleSpec("SECRET", re.compile(r"\bhf_[A-Za-z0-9]{20,}\b"), 0.97),
    _RuleSpec(
        "SECRET",
        re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"),
        0.96,
    ),
    _RuleSpec("SECRET", re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY-----"), 1.0),
    _RuleSpec("SECRET", re.compile(r"\bBearer\s+([A-Za-z0-9._~+/=-]{20,})\b"), 0.94, group=1),
    _RuleSpec(
        "SECRET",
        re.compile(
            r"\b(?:api[_-]?key|secret|token|password|passwd|pwd|mot de passe)\s*[:=]\s*"
            r"(?!(?:api[_-]?key|secret|token|password|passwd|pwd)\s*[:=])"
            r"[\"']?([^\s\"';,=]{6,})[\"']?",
            re.IGNORECASE,
        ),
        0.92,
        group=1,
    ),
    # Contact info (skip credential part inside user:pass@host URLs)
    _RuleSpec(
        "EMAIL_ADDRESS",
        re.compile(r"(?<![:/@])\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
        0.95,
    ),
    _RuleSpec(
        "PHONE_NUMBER",
        re.compile(
            r"(?:\+33|0033)[\s.-]?(?:\(0\)|0)?[\s.-]?[1-9](?:[\s.-]?\d{2}){4}\b"
            r"|\b0[1-9](?:[\s.-]?\d{2}){4}\b"
            r"|\+\d{1,3}[\s.-]?\(?\d{1,4}\)?(?:[\s.-]?\d{2,4}){2,4}\b"
        ),
        0.90,
        validator=phone_ok,
    ),
    # Network
    _RuleSpec(
        "IP_ADDRESS",
        re.compile(r"\b(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b"),
        0.90,
        validator=ip_address_ok,
    ),
    _RuleSpec(
        "URL",
        re.compile(
            r"\bhttps?://(?:[^\s:@/]+:[^\s@/]+@[^\s]+"
            r"|(?:localhost|127\.0\.0\.1|10\.\d+\.\d+\.\d+|192\.168\.\d+\.\d+"
            r"|172\.(?:1[6-9]|2\d|3[01])\.\d+\.\d+"
            r"|[A-Za-z0-9.-]+\.(?:local|internal))(?::\d+)?[^\s]*)",
            re.IGNORECASE,
        ),
        0.97,
    ),
    # Account numbers (labeled, must contain at least one digit)
    _RuleSpec(
        "ACCOUNT_NUMBER",
        re.compile(
            r"\b(?:account|compte|rib)(?:\s+client)?\s*(?:n[°o]?|#|number|num[eé]ro)?\s*[:#]?\s*"
            r"((?=[A-Z0-9-]*\d)[A-Z0-9][A-Z0-9-]{5,24})\b",
            re.IGNORECASE,
        ),
        0.85,
        group=1,
    ),
    # Personal / birth dates (labeled)
    _RuleSpec(
        "DATE_TIME",
        re.compile(
            r"\b(?:n[eé](?:e)?\s+le|date\s+de\s+naissance|born\s+on|dob|birth\s*date)"
            r"\s*[:\-]?\s*(\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{4}-\d{2}-\d{2})\b",
            re.IGNORECASE,
        ),
        0.85,
        group=1,
    ),
    # Contextual PERSON names (FR/EN)
    _RuleSpec(
        "PERSON",
        re.compile(
            r"\b(?:je m'appelle|mon nom est|my name is|i am|i'm|contact(?:ez)?|signed by)\s+"
            r"([A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ'-]+(?:\s+[A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ'-]+){1,2})\b",
            re.IGNORECASE,
        ),
        0.85,
        group=1,
    ),
    _RuleSpec(
        "PERSON",
        re.compile(
            r"\b(?:M\.|Mme|Mr\.|Mrs\.|Ms\.|Dr\.)\s+"
            r"([A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ'-]+(?:\s+[A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ'-]+)?)\b"
        ),
        0.85,
        group=1,
    ),
    # Contextual street addresses (FR/EN)
    _RuleSpec(
        "LOCATION",
        re.compile(
            r"\b\d{1,4}(?:\s?(?:bis|ter|[A-Z]))?,?\s+"
            r"(?:rue|avenue|av\.|boulevard|bd\.|all[eé]e|impasse|place|quai|chemin|route"
            r"|street|st\.|ave\.|road|rd\.|lane|ln\.|drive|dr\.|blvd\.)\s+"
            r"[A-Za-zÀ-ÖØ-öø-ÿ0-9' -]{2,50}"
            r"(?:,\s*(?:\d{5}\s+)?[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ'-]+)?",
            re.IGNORECASE,
        ),
        0.88,
    ),
)

_MAX_MATCHES_PER_RULE: Final[int] = 200


class NoopSpanDetector:
    """Empty span detector (used only in tests explicitly verifying zero span detections)."""

    is_enabled: bool = False

    def detect(self, texts: list[str], threshold: float) -> list[list[DetectedSpan]]:
        _ = threshold
        return [[] for _ in texts]

    def health(self) -> DetectorHealth:
        return DetectorHealth(model_name="disabled", model_revision="local-only")

    def close(self) -> None:
        return None


def _dedupe_spans(spans: list[DetectedSpan]) -> list[DetectedSpan]:
    ordered = sorted(spans, key=lambda s: (s.start, -s.score, -(s.end - s.start)))
    kept: list[DetectedSpan] = []
    for cand in ordered:
        if not kept or cand.start >= kept[-1].end:
            kept.append(cand)
            continue
        prev = kept[-1]
        cand_len = cand.end - cand.start
        prev_len = prev.end - prev.start
        if cand.score > prev.score or (cand.score == prev.score and cand_len > prev_len):
            kept[-1] = cand
    return kept


class BuiltinSpanDetector:
    """High-precision deterministic fallback covering all 9 span-routed entities without ONNX."""

    is_enabled: bool = False

    def detect(self, texts: list[str], threshold: float) -> list[list[DetectedSpan]]:
        rows: list[list[DetectedSpan]] = []
        for text in texts:
            if not text:
                rows.append([])
                continue
            found: list[DetectedSpan] = []
            for spec in _BUILTIN_SPAN_RULES:
                if spec.score < threshold:
                    continue
                for idx, match in enumerate(spec.pattern.finditer(text)):
                    if idx >= _MAX_MATCHES_PER_RULE:
                        break
                    start, end = match.span(spec.group)
                    if end <= start:
                        continue
                    snippet = text[start:end]
                    if spec.validator is not None and not spec.validator(snippet):
                        continue
                    if spec.label == "PERSON" and not snippet[0].isupper():
                        continue
                    found.append(DetectedSpan(start=start, end=end, label=spec.label, score=spec.score))
            rows.append(_dedupe_spans(found))
        return rows

    def health(self) -> DetectorHealth:
        return DetectorHealth(model_name="builtin-rules", model_revision="v1")

    def close(self) -> None:
        return None


class InProcessOnnxSpanDetector:
    """``SpanDetector`` adapter wrapping the in-process Privacy Filter ONNX engine."""

    is_enabled: bool = True

    def __init__(self, engine: OnnxEngineProtocol) -> None:
        self._engine = engine

    def detect(self, texts: list[str], threshold: float) -> list[list[DetectedSpan]]:
        if not texts:
            return []
        raw_rows = self._engine.detect(texts, list(PRIVACY_FILTER_REQUEST_LABELS), threshold)
        if len(raw_rows) != len(texts):
            raise SpanDetectorError(
                f"malformed detect output: expected {len(texts)} span rows, got {len(raw_rows)}"
            )
        return [_map_raw_spans(row, text) for row, text in zip(raw_rows, texts, strict=True)]

    def health(self) -> DetectorHealth:
        return DetectorHealth(
            model_name=self._engine.model_name,
            model_revision=self._engine.model_revision,
        )

    def close(self) -> None:
        self._engine.close()


def _map_raw_spans(row: list[RawDetectedSpan], text: str) -> list[DetectedSpan]:
    mapped: list[DetectedSpan] = []
    for span in row:
        if not (0 <= span.start <= span.end <= len(text)):
            raise SpanDetectorError(
                f"detector span out of bounds: start={span.start} end={span.end} text_len={len(text)}"
            )
        span_text = text[span.start : span.end]
        try:
            wire_id = type_privacy_filter_label(span.label, span_text)
        except ValueError as exc:
            raise SpanDetectorError(str(exc)) from exc
        mapped.append(
            DetectedSpan(
                start=span.start,
                end=span.end,
                label=wire_id,
                score=span.score,
            )
        )
    return mapped


def build_span_detector() -> SpanDetector:
    """Load the in-process ONNX engine if ``ENABLE_ONNX=true``, else use BuiltinSpanDetector."""
    if not settings.enable_onnx:
        logger.info("ENABLE_ONNX=false; using BuiltinSpanDetector + Presidio + Regex + Substring")
        return BuiltinSpanDetector()

    try:
        from domain.shield.engines.privacy_filter.engine import PrivacyFilterEngine

        engine = PrivacyFilterEngine.from_settings(
            PrivacyFilterSettings(
                max_batch_size=settings.onnx_max_batch_size,
                batch_window_ms=settings.onnx_batch_window_ms,
                queue_size=settings.onnx_queue_size,
                infer_timeout_s=settings.onnx_infer_timeout_s,
                max_sequence_length=settings.onnx_max_sequence_length,
                onnx_intra_op_threads=settings.onnx_intra_op_threads,
            )
        )
        return InProcessOnnxSpanDetector(engine)
    except Exception as exc:
        logger.warning(
            "Failed to initialize in-process ONNX engine (%s); falling back to BuiltinSpanDetector",
            exc,
        )
        return BuiltinSpanDetector()
