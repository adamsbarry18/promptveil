from __future__ import annotations

import csv
import io
import shutil
import subprocess
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from core.cancellation import raise_if_cancelled
from core.subprocesses import run_cancellable_process
from domain.shield.config import get_shield_bundle
from domain.shield.core.concurrency import ocr_slot
from domain.shield.core.models import ScanProfile
from domain.shield.core.utils import safe_float, safe_int
from domain.shield.processing.analysis import TextUnitProgressUpdate, filter_detections_for_redaction
from domain.shield.scanners.base import ScanDetection
from domain.shield.sources.image_ocr_source import ImageRedactionBox, analyze_image_ocr_with_shield

REDACTION_BOX_PADDING_PX = 2
TESSERACT_LANGUAGE_BY_ISO = {
    "en": "eng",
    "eng": "eng",
    "fr": "fra",
    "fra": "fra",
}


@dataclass(frozen=True)
class ImageFileShieldAnalysisResult:
    """Shield analysis result for uploaded image bytes.

    Implements ``HasSourceText`` via the ``source_text`` property so the
    image analyzer plugin can slice detected spans out of the OCR text when
    populating ``ShieldMatch.text``.
    """

    scan_detections: list[ScanDetection]
    overall_risk_score: float
    redaction_boxes: list[ImageRedactionBox]
    ocr_text: str
    sanitized_image_bytes: bytes
    sanitized_image_format: str
    ocr_metadata: dict[str, Any]

    @property
    def source_text(self) -> str | None:
        return self.ocr_text or None


def analyze_image_file_with_shield(
    *,
    profile: ScanProfile,
    image_bytes: bytes,
    source_id: str = "image",
    ocr_languages: list[str] | None = None,
    text_unit_progress_callback: Callable[[TextUnitProgressUpdate], None] | None = None,
) -> ImageFileShieldAnalysisResult:
    """
    Analyze and irreversibly redact sensitive text in an uploaded image.

    OCR is performed with the `tesseract` CLI, then detected spans are mapped to
    OCR word boxes and redacted directly on image pixels.
    """
    raise_if_cancelled()
    decode_started_at = time.perf_counter()
    image = _open_image(image_bytes)
    decode_elapsed_ms = _elapsed_ms(decode_started_at)
    output_format = _resolve_output_format(image)
    resolved_ocr_languages = _resolve_tesseract_languages(ocr_languages)
    ocr_started_at = time.perf_counter()
    ocr_result = _extract_ocr_result(image, languages=resolved_ocr_languages)
    ocr_elapsed_ms = _elapsed_ms(ocr_started_at)
    ocr_metadata = _build_ocr_metadata(
        image=image,
        image_bytes=image_bytes,
        ocr_result=ocr_result,
    )
    ocr_metadata.update(
        {
            "decode_elapsed_ms": decode_elapsed_ms,
            "ocr_elapsed_ms": ocr_elapsed_ms,
            "policy_scan_elapsed_ms": 0,
            "redaction_elapsed_ms": 0,
            "encode_elapsed_ms": 0,
            "ocr_languages_requested": list(ocr_languages or []),
            "ocr_languages_used": resolved_ocr_languages,
        }
    )

    if not ocr_metadata["ocr_word_count"]:
        return ImageFileShieldAnalysisResult(
                        scan_detections=[],
            overall_risk_score=0.0,
            redaction_boxes=[],
            ocr_text="",
            sanitized_image_bytes=image_bytes,
            sanitized_image_format=output_format,
            ocr_metadata=ocr_metadata,
        )

    policy_scan_started_at = time.perf_counter()
    raise_if_cancelled()
    analysis = analyze_image_ocr_with_shield(
        profile=profile,
        ocr_result=ocr_result,
        source_id=source_id,
        text_unit_progress_callback=text_unit_progress_callback,
    )
    ocr_metadata["policy_scan_elapsed_ms"] = _elapsed_ms(policy_scan_started_at)

    redaction_boxes = list(analysis.redaction_boxes)
    redacting_detections = filter_detections_for_redaction(analysis.scan_detections, profile)
    if redacting_detections and not redaction_boxes:
        # Fail-safe: if detections exist but OCR-to-box mapping failed, redact the full image.
        redaction_boxes = [
            ImageRedactionBox(
                left=0,
                top=0,
                width=image.width,
                height=image.height,
                entity="UNMAPPED_DETECTION",
                score=1.0,
                text="",
            )
        ]

    sanitized_image_bytes = image_bytes
    if redaction_boxes:
        raise_if_cancelled()
        redaction_started_at = time.perf_counter()
        redacted_image = _apply_redaction_boxes(image, redaction_boxes)
        ocr_metadata["redaction_elapsed_ms"] = _elapsed_ms(redaction_started_at)
        encode_started_at = time.perf_counter()
        sanitized_image_bytes = _encode_image(redacted_image, output_format=output_format)
        ocr_metadata["encode_elapsed_ms"] = _elapsed_ms(encode_started_at)
        if not sanitized_image_bytes:
            raise ValueError("Failed to encode sanitized image.")

    return ImageFileShieldAnalysisResult(
                scan_detections=analysis.scan_detections,
        overall_risk_score=analysis.overall_risk_score,
        redaction_boxes=redaction_boxes,
        ocr_text=analysis.ocr_text,
        sanitized_image_bytes=sanitized_image_bytes,
        sanitized_image_format=output_format,
        ocr_metadata=ocr_metadata,
    )


def _open_image(image_bytes: bytes) -> Any:
    try:
        from PIL import Image, ImageOps
    except ModuleNotFoundError as exc:  # pragma: no cover - runtime guard
        raise ValueError("Pillow is required for image redaction.") from exc

    try:
        with io.BytesIO(image_bytes) as stream:
            image: Any = Image.open(stream)
            input_format = getattr(image, "format", None)
            image_pixels = int(image.width) * int(image.height)
            max_image_pixels = get_shield_bundle().resource_limits.max_image_pixels
            if image_pixels > max_image_pixels:
                raise ValueError(
                    f"Image exceeds pixel limit ({image_pixels} > {max_image_pixels})."
                )
            image.load()
            transposed = ImageOps.exif_transpose(image)
            if transposed is not None:
                image = transposed
            if input_format:
                image.format = input_format
        return image
    except Exception as exc:
        raise ValueError(f"Invalid image payload: {exc}") from exc


def _prepare_image_for_ocr(image: Any) -> Any:
    """Composite transparent images onto a white background before RGB conversion."""
    has_alpha = image.mode in {"RGBA", "LA"} or "transparency" in getattr(image, "info", {})
    if not has_alpha:
        return image.convert("RGB")
    from PIL import Image

    rgba = image.convert("RGBA")
    background = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
    return Image.alpha_composite(background, rgba).convert("RGB")


def _extract_ocr_result(
    image: Any,
    *,
    languages: list[str] | None = None,
) -> dict[str, list[Any]]:
    if not shutil.which("tesseract"):
        raise ValueError("Tesseract OCR is not installed in AI runtime.")

    with tempfile.NamedTemporaryFile(suffix=".png") as tmp_input:
        _prepare_image_for_ocr(image).save(tmp_input.name, format="PNG")
        command = ["tesseract", tmp_input.name, "stdout", "--oem", "1", "--psm", "11"]
        if languages:
            command.extend(["-l", "+".join(languages)])
        command.append("tsv")
        with ocr_slot():
            process = _run_tesseract(command)

    if process.returncode != 0:
        error_output = (process.stderr or process.stdout or "").strip()
        raise ValueError(f"Tesseract OCR failed: {error_output or 'unknown error'}")

    return _parse_tesseract_tsv(process.stdout)


def _run_tesseract(command: list[str]) -> subprocess.CompletedProcess[str]:
    timeout_seconds = get_shield_bundle().resource_limits.tesseract_timeout_seconds
    try:
        return run_cancellable_process(command, timeout_seconds=timeout_seconds)
    except subprocess.TimeoutExpired as exc:
        raise ValueError(
            f"Tesseract OCR exceeded the {timeout_seconds:g}-second limit."
        ) from exc


def _resolve_tesseract_languages(requested_languages: list[str] | None) -> list[str]:
    available_languages = _available_tesseract_languages()
    requested_codes: list[str] = []
    for language in requested_languages or []:
        code = TESSERACT_LANGUAGE_BY_ISO.get(str(language).strip().lower())
        if code and code not in requested_codes:
            requested_codes.append(code)

    resolved = [code for code in requested_codes if code in available_languages]
    if resolved:
        return resolved
    bilingual_default: list[str] = [code for code in ("fra", "eng") if code in available_languages]
    if bilingual_default:
        return bilingual_default
    return []


@lru_cache(maxsize=1)
def _available_tesseract_languages() -> frozenset[str]:
    if not shutil.which("tesseract"):
        return frozenset()
    try:
        process = run_cancellable_process(
            ["tesseract", "--list-langs"],
            timeout_seconds=get_shield_bundle().resource_limits.tesseract_timeout_seconds,
        )
    except subprocess.TimeoutExpired:
        return frozenset()
    if process.returncode != 0:
        return frozenset()
    lines = (process.stdout or "").splitlines()
    return frozenset(line.strip() for line in lines if line.strip() and " " not in line.strip())


def _elapsed_ms(started_at: float) -> int:
    return max(0, int((time.perf_counter() - started_at) * 1000))


def _parse_tesseract_tsv(tsv_text: str) -> dict[str, list[Any]]:
    result: dict[str, list[Any]] = {
        "text": [],
        "left": [],
        "top": [],
        "width": [],
        "height": [],
        "conf": [],
        "block_num": [],
        "par_num": [],
        "line_num": [],
    }
    if not tsv_text.strip():
        return result

    reader = csv.DictReader(io.StringIO(tsv_text), delimiter="\t")
    for row in reader:
        text = (row.get("text") or "").strip()
        if not text:
            continue

        result["text"].append(text)
        result["left"].append(safe_int(row.get("left")))
        result["top"].append(safe_int(row.get("top")))
        result["width"].append(safe_int(row.get("width")))
        result["height"].append(safe_int(row.get("height")))
        result["conf"].append(safe_float(row.get("conf")))
        result["block_num"].append(safe_int(row.get("block_num")))
        result["par_num"].append(safe_int(row.get("par_num")))
        result["line_num"].append(safe_int(row.get("line_num")))

    return result


def _build_ocr_metadata(
    *,
    image: Any,
    image_bytes: bytes,
    ocr_result: dict[str, list[Any]],
) -> dict[str, Any]:
    texts = [str(text) for text in ocr_result.get("text", []) if str(text or "").strip()]
    confidences = [
        float(confidence)
        for confidence in ocr_result.get("conf", [])
        if isinstance(confidence, int | float) and float(confidence) >= 0
    ]
    avg_confidence = (
        round(sum(confidences) / len(confidences), 2)
        if confidences
        else None
    )
    return {
        "input_bytes": len(image_bytes),
        "image_width": int(getattr(image, "width", 0) or 0),
        "image_height": int(getattr(image, "height", 0) or 0),
        "image_pixels": int(getattr(image, "width", 0) or 0) * int(getattr(image, "height", 0) or 0),
        "image_mode": str(getattr(image, "mode", "") or ""),
        "image_format": str(getattr(image, "format", "") or ""),
        "ocr_word_count": len(texts),
        "ocr_char_count": sum(len(text) for text in texts),
        "ocr_confidence_avg": avg_confidence,
        "ocr_confidence_min": round(min(confidences), 2) if confidences else None,
        "ocr_confidence_max": round(max(confidences), 2) if confidences else None,
        "ocr_quality": _ocr_quality_label(avg_confidence, word_count=len(texts)),
    }


def _ocr_quality_label(avg_confidence: float | None, *, word_count: int) -> str:
    if word_count <= 0:
        return "empty"
    if avg_confidence is None:
        return "unknown"
    if avg_confidence >= 85:
        return "high"
    if avg_confidence >= 60:
        return "medium"
    return "low"


def _apply_redaction_boxes(image: Any, boxes: list[ImageRedactionBox]) -> Any:
    try:
        from PIL import ImageDraw
    except ModuleNotFoundError as exc:  # pragma: no cover - runtime guard
        raise ValueError("Pillow is required for image redaction.") from exc

    redacted = image.copy()
    if redacted.mode not in {"RGB", "RGBA"}:
        redacted = redacted.convert("RGB")

    draw = ImageDraw.Draw(redacted)
    fill_color: tuple[int, int, int] | tuple[int, int, int, int]
    fill_color = (0, 0, 0, 255) if redacted.mode == "RGBA" else (0, 0, 0)

    image_width, image_height = redacted.size
    for box in boxes:
        if box.width <= 0 or box.height <= 0:
            continue

        x1 = max(0, int(box.left) - REDACTION_BOX_PADDING_PX)
        y1 = max(0, int(box.top) - REDACTION_BOX_PADDING_PX)
        x2 = min(image_width, int(box.left) + int(box.width) + REDACTION_BOX_PADDING_PX)
        y2 = min(image_height, int(box.top) + int(box.height) + REDACTION_BOX_PADDING_PX)
        if x2 <= x1 or y2 <= y1:
            continue

        draw.rectangle([(x1, y1), (x2, y2)], fill=fill_color)

    return redacted


def _resolve_output_format(image: Any) -> str:
    input_format = str(getattr(image, "format", "") or "").upper()
    if input_format in {"PNG", "JPEG", "WEBP"}:
        return input_format
    if input_format == "JPG":
        return "JPEG"
    return "PNG"


def _encode_image(image: Any, *, output_format: str) -> bytes:
    normalized_format = output_format.upper()
    if normalized_format not in {"PNG", "JPEG", "WEBP"}:
        normalized_format = "PNG"

    if normalized_format == "JPEG":
        image_to_save = image.convert("RGB")
    else:
        image_to_save = image.convert("RGBA") if image.mode == "RGBA" else image.convert("RGB")

    # `optimize=True` re-runs the encoder multiple times to minimize output size;
    # for redacted screenshots/photos this can cost many seconds while only
    # shaving a few percent off the payload, which is dwarfed by the cost of
    # streaming the base64 back to the caller anyway.
    save_kwargs: dict[str, Any] = {}
    if normalized_format == "JPEG":
        save_kwargs["quality"] = 90

    buffer = io.BytesIO()
    image_to_save.save(buffer, format=normalized_format, **save_kwargs)
    return buffer.getvalue()
