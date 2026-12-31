from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from charset_normalizer import from_bytes

from domain.shield.core.models import ScanProfile
from domain.shield.processing.analysis import (
    TextUnit,
    TextUnitProgressUpdate,
    analyze_text_units,
    anonymize_text_for_profile,
)
from domain.shield.scanners.base import ScanDetection


@dataclass(frozen=True)
class TextFileShieldAnalysisResult:
    """Shield analysis result for plain text-like files (txt/md/csv/json/xml).

    Implements ``HasSourceText`` (offsets in ``scan_detections`` index into
    ``source_text``).
    """

    scan_detections: list[ScanDetection]
    overall_risk_score: float
    sanitized_text_bytes: bytes
    encoding: str
    source_text: str | None = None


def analyze_text_file_with_shield(
    *,
    profile: ScanProfile,
    file_bytes: bytes,
    source_id: str,
    text_unit_progress_callback: Callable[[TextUnitProgressUpdate], None] | None = None,
) -> TextFileShieldAnalysisResult:
    text, encoding = _decode_text_payload(file_bytes)
    text_unit = TextUnit(
        text=text,
        source_type="text_file",
        source_id=source_id,
        metadata={"encoding": encoding},
    )
    analysis = analyze_text_units(
        text_units=[text_unit],
        profile=profile,
        progress_callback=text_unit_progress_callback,
    )

    unit_analysis = analysis.unit_analyses[0] if analysis.unit_analyses else None
    if unit_analysis is None:
        return TextFileShieldAnalysisResult(
            scan_detections=analysis.scan_detections,
            overall_risk_score=analysis.overall_risk_score,
            sanitized_text_bytes=file_bytes,
            encoding=encoding,
            source_text=text,
        )

    if not unit_analysis.scan_result.scan_detections:
        return TextFileShieldAnalysisResult(
            scan_detections=analysis.scan_detections,
            overall_risk_score=analysis.overall_risk_score,
            sanitized_text_bytes=file_bytes,
            encoding=encoding,
            source_text=text,
        )

    if unit_analysis.sanitized_text is not None:
        sanitized_text = unit_analysis.sanitized_text
    else:
        sanitized_text = anonymize_text_for_profile(
            text,
            unit_analysis.scan_result.scan_detections,
            profile,
        )

    return TextFileShieldAnalysisResult(
        scan_detections=analysis.scan_detections,
        overall_risk_score=analysis.overall_risk_score,
        sanitized_text_bytes=sanitized_text.encode(encoding=encoding, errors="replace"),
        encoding=encoding,
        source_text=text,
    )


def _decode_text_payload(file_bytes: bytes) -> tuple[str, str]:
    if not file_bytes:
        return "", "utf-8"

    if file_bytes.startswith(b"\xef\xbb\xbf"):
        return file_bytes.decode("utf-8-sig"), "utf-8-sig"

    try:
        return file_bytes.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        pass

    best_match = from_bytes(file_bytes).best()
    if best_match is not None and best_match.encoding:
        return str(best_match), best_match.encoding

    for encoding in ("utf-16", "latin-1"):
        try:
            return file_bytes.decode(encoding), encoding
        except UnicodeDecodeError:
            continue

    raise ValueError("Unable to decode text payload with a supported encoding.")
