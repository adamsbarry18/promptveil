"""PDF shield extract and redact orchestration.

Body text uses MuPDF extract and redact-by-rect. Annotation fields and
image preflight stay on pypdf. OCR apply is unchanged and runs before
body-text redact.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from io import BytesIO
from typing import Any

from pypdf import PdfReader

from core.cancellation import CancellationError, raise_if_cancelled
from core.logger import get_logger
from domain.shield.artifacts.pdf_delivery import recommend_pdf_delivery
from domain.shield.config import get_shield_bundle
from domain.shield.core.models import ScanProfile
from domain.shield.processing.analysis import (
    TextUnitAnalysis,
    TextUnitProgressUpdate,
    analyze_text_units,
    filter_detections_for_redaction,
)
from domain.shield.scanners.base import ScanDetection
from domain.shield.sources.image_file_source import analyze_image_file_with_shield
from domain.shield.sources.pdf_image_redaction import (
    PdfImageRedactionDependencies,
    PdfImageRedactionResult,
    empty_pdf_image_redaction,
    redact_pdf_embedded_images,
    redact_scanned_pdf_pages,
)
from domain.shield.sources.pdf_image_redaction import (
    replace_embedded_image as _replace_page_image,
)
from domain.shield.sources.pdf_ocr_pool import analyze_pdf_ocr_jobs
from domain.shield.sources.pdf_rect_redaction import extract_pdf_body_texts
from domain.shield.sources.pdf_rect_redaction import (
    redact_pdf_body_text as _redact_pdf_body_text,
)
from domain.shield.sources.pdf_stream_redaction import (
    annotation_value_to_text as _annotation_value_to_text,
)
from domain.shield.sources.pdf_stream_redaction import (
    redact_pdf_annotation_texts as _redact_pdf_annotation_texts,
)
from domain.shield.sources.pdf_text_source import (
    PdfAnnotationText,
    PdfExtractedContent,
    PdfImagePreflight,
    PdfPageContent,
    PdfTextUnitBuildResult,
    build_pdf_text_source,
    project_pdf_detection,
)
from domain.shield.sources.pdf_text_source import (
    annotation_source_id as _annotation_source_id,
)
from domain.shield.sources.pdf_visual_redaction import (
    blackout_page as _blackout_page,
)
from domain.shield.sources.pdf_visual_redaction import (
    render_pdf_page_to_png as _render_pdf_page_to_png,
)
from domain.shield.sources.pdf_visual_redaction import (
    replace_page_with_image as _replace_page_with_image,
)

logger = get_logger("shield.pdf")
ANNOTATION_TEXT_KEYS = ("/Contents", "/T", "/Subj", "/Subject", "/V", "/TU", "/RC")
PDF_PREFLIGHT_TEXT_MIN_CHARS = 10
PDF_PREFLIGHT_SCANNED_PAGE_RATIO = 0.8
BOUNDING_BOX_METADATA_KEYS = frozenset(
    {
        "bbox",
        "box",
        "boxes",
        "rect",
        "rects",
        "polygon",
        "polygons",
        "quad",
        "quads",
        "x",
        "y",
        "x0",
        "y0",
        "x1",
        "y1",
        "left",
        "top",
        "width",
        "height",
    }
)


@dataclass(frozen=True)
class PdfPreflightProfile:
    """Routing profile derived from cheap PDF extraction."""

    preflight_class: str
    page_count: int
    text_char_count: int
    pages_with_text: int
    image_count: int
    pages_with_images: int
    scanned_candidate: bool


@dataclass(frozen=True)
class PdfShieldAnalysisResult:
    """Result of shield analysis and annotation for a PDF."""
    scan_detections: list[ScanDetection]
    overall_risk_score: float
    annotated_pdf_bytes: bytes
    source_text_by_id: dict[str, str]
    metadata: dict[str, Any]


def extract_pdf_pages(pdf_bytes: bytes) -> list[PdfPageContent]:
    """Extract per-page MuPDF body text for scan and leftover checks."""
    page_texts = extract_pdf_body_texts(pdf_bytes)
    _validate_pdf_page_count(len(page_texts))
    pages: list[PdfPageContent] = []
    text_char_count = 0

    for page_number, text in enumerate(page_texts, start=1):
        raise_if_cancelled()
        text_char_count += len(text)
        _validate_pdf_text_char_count(text_char_count)
        pages.append(PdfPageContent(page_number=page_number, text=text))

    return pages


def extract_pdf_content_for_analysis(pdf_bytes: bytes) -> PdfExtractedContent:
    """Extract MuPDF body text plus pypdf annotation fields and image counts."""
    page_texts = extract_pdf_body_texts(pdf_bytes)
    _validate_pdf_page_count(len(page_texts))
    reader = PdfReader(BytesIO(pdf_bytes))
    _validate_pdf_page_count(len(reader.pages))
    pages: list[PdfPageContent] = []
    annotation_texts: list[PdfAnnotationText] = []
    image_count = 0
    image_bytes = 0
    pages_with_images = 0
    image_probe_errors = 0
    text_char_count = 0

    for page_number, text in enumerate(page_texts, start=1):
        raise_if_cancelled()
        text_char_count += len(text)
        _validate_pdf_text_char_count(text_char_count)
        pages.append(PdfPageContent(page_number=page_number, text=text))

    for page_number, page in enumerate(reader.pages, start=1):
        raise_if_cancelled()
        page_annotation_texts = _extract_pdf_annotation_texts_from_page(
            page_number=page_number,
            page=page,
        )
        text_char_count += sum(len(item.text) for item in page_annotation_texts)
        _validate_pdf_text_char_count(text_char_count)
        annotation_texts.extend(page_annotation_texts)

        try:
            image_items = list(page.images.items())
        except CancellationError:
            raise
        except Exception:
            image_probe_errors += 1
            continue

        if image_items:
            pages_with_images += 1
            image_count += len(image_items)
            for _, image_file in image_items:
                image_data = getattr(image_file, "data", None)
                if isinstance(image_data, (bytes, bytearray)):
                    image_bytes += len(image_data)
                    max_pdf_image_bytes = get_shield_bundle().resource_limits.max_pdf_image_bytes
                    if image_bytes > max_pdf_image_bytes:
                        raise ValueError(
                            "PDF embedded image content exceeds limit "
                            f"({image_bytes} > {max_pdf_image_bytes})."
                        )

    return PdfExtractedContent(
        pages=pages,
        annotation_texts=annotation_texts,
        image_preflight=PdfImagePreflight(
            image_count=image_count,
            image_bytes=image_bytes,
            pages_with_images=pages_with_images,
            image_probe_errors=image_probe_errors,
        ),
    )


def _validate_pdf_page_count(page_count: int) -> None:
    max_pdf_pages = get_shield_bundle().resource_limits.max_pdf_pages
    if page_count > max_pdf_pages:
        raise ValueError(f"PDF has too many pages ({page_count} > {max_pdf_pages}).")


def _validate_pdf_text_char_count(text_char_count: int) -> None:
    max_pdf_text_chars = get_shield_bundle().resource_limits.max_pdf_text_chars
    if text_char_count > max_pdf_text_chars:
        raise ValueError(
            f"PDF extracted text exceeds limit ({text_char_count} > {max_pdf_text_chars})."
        )


def _extract_pdf_annotation_texts_from_page(*, page_number: int, page: Any) -> list[PdfAnnotationText]:
    annots = page.get("/Annots")
    if annots is None:
        return []

    items: list[PdfAnnotationText] = []
    for annotation_index, annotation_ref in enumerate(annots):
        try:
            annotation_obj = annotation_ref.get_object()
        except CancellationError:
            raise
        except Exception:
            continue

        for key in ANNOTATION_TEXT_KEYS:
            text = _annotation_value_to_text(annotation_obj.get(key))
            if not text or not text.strip():
                continue
            items.append(
                PdfAnnotationText(
                    page_number=page_number,
                    annotation_index=annotation_index,
                    key=key,
                    text=text,
                )
            )

    return items


def _build_pdf_preflight_profile(
    *,
    pages: list[PdfPageContent],
    image_preflight: PdfImagePreflight,
) -> PdfPreflightProfile:
    page_count = len(pages)
    text_char_count = sum(len((page.text or "").strip()) for page in pages)
    pages_with_text = sum(1 for page in pages if (page.text or "").strip())
    scanned_candidate = _is_scanned_pdf_candidate(
        page_count=page_count,
        text_char_count=text_char_count,
        image_preflight=image_preflight,
    )

    if page_count <= 0:
        preflight_class = "unknown"
    elif scanned_candidate:
        preflight_class = "scanned_candidate"
    elif pages_with_text > 0 and image_preflight.image_count > 0:
        preflight_class = "hybrid"
    elif pages_with_text > 0:
        preflight_class = "text_native"
    else:
        preflight_class = "unknown"

    return PdfPreflightProfile(
        preflight_class=preflight_class,
        page_count=page_count,
        text_char_count=text_char_count,
        pages_with_text=pages_with_text,
        image_count=image_preflight.image_count,
        pages_with_images=image_preflight.pages_with_images,
        scanned_candidate=scanned_candidate,
    )


def _pdf_scan_parallelism_mode() -> str:
    return get_shield_bundle().pdf_ocr.scan_parallelism_mode


def _resolve_pdf_scan_scheduler_mode(
    *,
    pages: list[PdfPageContent],
    annotation_texts: list[PdfAnnotationText],
) -> str:
    configured_mode = _pdf_scan_parallelism_mode()
    if configured_mode != "auto":
        return configured_mode

    default_chunk_size = get_shield_bundle().chunking.default_chunk_size
    has_long_pages = any(len(page.text or "") > default_chunk_size for page in pages)
    if has_long_pages:
        return "chunk"

    pages_with_text = sum(1 for page in pages if (page.text or "").strip())
    prepared_units = pages_with_text + sum(
        1 for annotation in annotation_texts if (annotation.text or "").strip()
    )
    unit_threshold = get_shield_bundle().parallelism.unit_scan_parallel_min_prepared_units
    if prepared_units >= unit_threshold:
        return "unit"
    if pages_with_text >= 2:
        return "unit"

    return "off"


def _build_pdf_ocr_languages_by_page(
    *,
    pages: list[PdfPageContent],
    unit_analyses: Sequence[TextUnitAnalysis],
) -> dict[int, list[str]]:
    page_language_weights: dict[int, dict[str, int]] = {}
    document_language_weights: dict[str, int] = {}
    for unit_analysis in unit_analyses:
        text_unit = unit_analysis.text_unit
        if text_unit.source_type != "pdf_page":
            continue
        metadata = text_unit.metadata
        page_number_raw = metadata.get("page_number")
        if not isinstance(page_number_raw, (str, int, float)):
            continue
        try:
            page_number = int(page_number_raw or 0)
        except (TypeError, ValueError):
            continue
        language = unit_analysis.detected_language.strip().lower()
        if page_number <= 0 or not language:
            continue
        weight = max(1, len(text_unit.text))
        page_weights = page_language_weights.setdefault(page_number, {})
        page_weights[language] = page_weights.get(language, 0) + weight
        document_language_weights[language] = document_language_weights.get(language, 0) + weight

    document_languages = _languages_by_weight(document_language_weights)
    languages_by_page: dict[int, list[str]] = {}
    for page in pages:
        page_languages = _languages_by_weight(page_language_weights.get(page.page_number, {}))
        combined_languages = [*page_languages, *document_languages]
        languages_by_page[page.page_number] = list(dict.fromkeys(combined_languages))[:2]
    return languages_by_page


def _languages_by_weight(weights: dict[str, int]) -> list[str]:
    return [language for language, _ in sorted(weights.items(), key=lambda item: (-item[1], item[0]))]


def _build_pdf_text_units(
    *,
    pages: list[PdfPageContent],
    annotation_texts: list[PdfAnnotationText],
    scheduler_mode: str,
) -> PdfTextUnitBuildResult:
    return build_pdf_text_source(
        content=PdfExtractedContent(
            pages=pages,
            annotation_texts=annotation_texts,
            image_preflight=PdfImagePreflight(
                image_count=0,
                image_bytes=0,
                pages_with_images=0,
                image_probe_errors=0,
            ),
        ),
        scheduler_mode=scheduler_mode,
    )


def redact_pdf(
    pdf_bytes: bytes,
    text_ranges_by_page: dict[int, list[tuple[int, int, str]]],
    *,
    page_text_by_index: dict[int, str] | None = None,
) -> bytes:
    """Redact body-text detections with MuPDF redact-by-rect.

    ``page_text_by_index`` is the scanned body text for offset or exact-fragment
    mapping. A leftover fragment or apply failure blackouts that page.
    """
    if not text_ranges_by_page:
        return pdf_bytes
    return _redact_pdf_body_text(
        pdf_bytes,
        text_ranges_by_page,
        page_text_by_index=page_text_by_index,
        max_pdf_pages=get_shield_bundle().resource_limits.max_pdf_pages,
    )


def analyze_pdf_with_shield(
    *,
    profile: ScanProfile,
    pdf_bytes: bytes,
    text_unit_progress_callback: Callable[[TextUnitProgressUpdate], None] | None = None,
) -> PdfShieldAnalysisResult:
    """Scan a PDF and return a redacted copy.

    OCR apply (embedded or scanned) runs first and is unchanged. Body-text
    redact-by-rect then consumes those bytes. Annotation field drop stays on
    pypdf.
    """
    started_at = time.perf_counter()
    timings_ms: dict[str, int] = {}

    logger.info(
        "pdf.pipeline.start: input_bytes=%d entities=%d",
        len(pdf_bytes),
        len(profile.entities),
    )
    stage_started_at = time.perf_counter()
    extracted_content = extract_pdf_content_for_analysis(pdf_bytes)
    timings_ms["extract_pdf_inputs"] = _elapsed_ms(stage_started_at)

    redaction_ranges_by_page: dict[int, list[tuple[int, int, str]]] = {}
    annotation_ranges_by_source: dict[str, list[tuple[int, int, str]]] = {}
    annotation_by_source: dict[str, PdfAnnotationText] = {}
    pages = extracted_content.pages
    annotation_texts = extracted_content.annotation_texts
    image_preflight = extracted_content.image_preflight
    preflight_profile = _build_pdf_preflight_profile(
        pages=pages,
        image_preflight=image_preflight,
    )
    scheduler_mode = _resolve_pdf_scan_scheduler_mode(
        pages=pages,
        annotation_texts=annotation_texts,
    )
    logger.info(
        "pdf.pipeline.extracted: elapsed_ms=%d pages=%d annotations=%d images=%d pages_with_images=%d "
        "text_chars=%d preflight_class=%s scheduler_mode=%s",
        timings_ms["extract_pdf_inputs"],
        len(pages),
        len(annotation_texts),
        image_preflight.image_count,
        image_preflight.pages_with_images,
        preflight_profile.text_char_count,
        preflight_profile.preflight_class,
        scheduler_mode,
    )
    text_unit_build = build_pdf_text_source(
        content=extracted_content,
        scheduler_mode=scheduler_mode,
    )
    pages_by_source_id = {f"page:{page.page_number}": page for page in pages}
    source_text_by_id = dict(text_unit_build.source_text_by_id)
    for annotation in annotation_texts:
        source_id = _annotation_source_id(annotation)
        annotation_by_source[source_id] = annotation

    stage_started_at = time.perf_counter()
    analysis = analyze_text_units(
        text_units=text_unit_build.text_units,
        profile=profile,
        progress_callback=text_unit_progress_callback,
        unit_parallelism_enabled=scheduler_mode in {"unit", "chunk"},
        chunk_parallelism_enabled=False,
    )
    timings_ms["scan_text_units"] = _elapsed_ms(stage_started_at)
    logger.info(
        "pdf.pipeline.scanned: elapsed_ms=%d text_units=%d chunks=%d detections=%d risk=%.4f",
        timings_ms["scan_text_units"],
        len(text_unit_build.text_units),
        text_unit_build.chunk_count,
        len(analysis.scan_detections),
        analysis.overall_risk_score,
    )
    ocr_languages_by_page = _build_pdf_ocr_languages_by_page(
        pages=pages,
        unit_analyses=analysis.unit_analyses,
    )
    logger.info("pdf.pipeline.ocr_languages: by_page=%s", ocr_languages_by_page)

    stage_started_at = time.perf_counter()
    for unit_analysis in analysis.unit_analyses:
        raise_if_cancelled()
        source_id = unit_analysis.text_unit.source_id
        source_type = unit_analysis.text_unit.source_type

        if source_type == "pdf_annotation":
            for detection in unit_analysis.scan_result.scan_detections:
                if not filter_detections_for_redaction(
                    [detection], profile
                ):
                    continue
                for projection in project_pdf_detection(
                    segment_map=text_unit_build.segment_map,
                    unit_id=source_id,
                    detection=detection,
                ):
                    annotation_text = annotation_by_source.get(projection.segment.source_id)
                    source_text = (
                        annotation_text.text if annotation_text is not None else unit_analysis.text_unit.text
                    )
                    start = max(0, min(int(projection.start), len(source_text)))
                    end = max(start, min(int(projection.end), len(source_text)))
                    if end <= start:
                        continue
                    annotation_ranges_by_source.setdefault(
                        projection.segment.source_id,
                        [],
                    ).append((start, end, detection.entity))
            continue

        if source_type == "pdf_page":
            for detection in unit_analysis.scan_result.scan_detections:
                if not filter_detections_for_redaction(
                    [detection], profile
                ):
                    continue
                for projection in project_pdf_detection(
                    segment_map=text_unit_build.segment_map,
                    unit_id=source_id,
                    detection=detection,
                ):
                    page = pages_by_source_id.get(projection.segment.source_id)
                    if not page:
                        continue
                    start = max(0, min(int(projection.start), len(page.text)))
                    end = max(start, min(int(projection.end), len(page.text)))
                    if end <= start:
                        continue
                    page_redaction_ranges = redaction_ranges_by_page.setdefault(
                        page.page_number - 1,
                        [],
                    )
                    page_redaction_ranges.append((start, end, detection.entity))
    timings_ms["build_redaction_ranges"] = _elapsed_ms(stage_started_at)
    text_redaction_candidate_count = sum(len(ranges) for ranges in redaction_ranges_by_page.values())
    annotation_redaction_candidate_count = sum(len(ranges) for ranges in annotation_ranges_by_source.values())
    logger.info(
        "pdf.pipeline.redaction_ranges: elapsed_ms=%d pages_with_ranges=%d "
        "text_ranges=%d annotation_ranges=%d",
        timings_ms["build_redaction_ranges"],
        len(redaction_ranges_by_page),
        text_redaction_candidate_count,
        annotation_redaction_candidate_count,
    )

    embedded_image_ocr_skip_reason = _embedded_image_ocr_skip_reason(preflight_profile)
    if preflight_profile.preflight_class == "scanned_candidate" and image_preflight.image_count:
        logger.info(
            "pdf.pipeline.redact_scanned_pages.start: image_count=%d pages_with_images=%d input_bytes=%d",
            image_preflight.image_count,
            image_preflight.pages_with_images,
            len(pdf_bytes),
        )
        stage_started_at = time.perf_counter()
        image_redaction = _redact_scanned_pdf_pages(
            pdf_bytes=pdf_bytes,
            profile=profile,
            image_preflight=image_preflight,
            ocr_languages_by_page=ocr_languages_by_page,
            text_unit_progress_callback=text_unit_progress_callback,
        )
        timings_ms["redact_scanned_pages"] = _elapsed_ms(stage_started_at)
        timings_ms["redact_embedded_images"] = 0
    elif embedded_image_ocr_skip_reason:
        logger.info(
            "pdf.pipeline.redact_embedded_images.skipped: reason=%s image_count=%d pages_with_images=%d "
            "text_chars=%d pages_with_text=%d input_bytes=%d",
            embedded_image_ocr_skip_reason,
            image_preflight.image_count,
            image_preflight.pages_with_images,
            preflight_profile.text_char_count,
            preflight_profile.pages_with_text,
            len(pdf_bytes),
        )
        image_redaction = _empty_pdf_image_redaction(
            pdf_bytes=pdf_bytes,
            image_preflight=image_preflight,
            stage_skipped=embedded_image_ocr_skip_reason,
        )
        timings_ms["redact_embedded_images"] = 0
        timings_ms["redact_scanned_pages"] = 0
    elif image_preflight.image_count:
        logger.info(
            "pdf.pipeline.redact_embedded_images.start: image_count=%d pages_with_images=%d input_bytes=%d",
            image_preflight.image_count,
            image_preflight.pages_with_images,
            len(pdf_bytes),
        )
        stage_started_at = time.perf_counter()
        image_redaction = _redact_pdf_embedded_images(
            pdf_bytes=pdf_bytes,
            profile=profile,
            ocr_languages_by_page=ocr_languages_by_page,
            text_unit_progress_callback=text_unit_progress_callback,
        )
        timings_ms["redact_embedded_images"] = _elapsed_ms(stage_started_at)
        timings_ms["redact_scanned_pages"] = 0
    else:
        image_redaction = _empty_pdf_image_redaction(
            pdf_bytes=pdf_bytes,
            image_preflight=image_preflight,
            stage_skipped="no_embedded_images",
        )
        timings_ms["redact_embedded_images"] = 0
        timings_ms["redact_scanned_pages"] = 0
    logger.info(
        "pdf.pipeline.image_redaction.done: scanned_elapsed_ms=%d embedded_elapsed_ms=%d output_bytes=%d "
        "image_detections=%d image_modified=%s image_metrics=%s",
        timings_ms["redact_scanned_pages"],
        timings_ms["redact_embedded_images"],
        len(image_redaction.pdf_bytes),
        len(image_redaction.scan_detections),
        bool((image_redaction.metadata or {}).get("modified")),
        image_redaction.metadata or {},
    )

    stage_started_at = time.perf_counter()
    logger.info(
        "pdf.pipeline.redact_text_streams.start: pages_with_ranges=%d text_ranges=%d input_bytes=%d",
        len(redaction_ranges_by_page),
        text_redaction_candidate_count,
        len(image_redaction.pdf_bytes),
    )
    redacted_pdf = redact_pdf(
        image_redaction.pdf_bytes,
        redaction_ranges_by_page,
        page_text_by_index={page.page_number - 1: page.text for page in pages},
    )
    timings_ms["redact_text_streams"] = _elapsed_ms(stage_started_at)
    logger.info(
        "pdf.pipeline.redact_text_streams.done: elapsed_ms=%d output_bytes=%d",
        timings_ms["redact_text_streams"],
        len(redacted_pdf),
    )

    stage_started_at = time.perf_counter()
    redacted_pdf = _redact_pdf_annotation_texts(
        pdf_bytes=redacted_pdf,
        annotation_ranges_by_source=annotation_ranges_by_source,
        annotation_by_source=annotation_by_source,
    )
    timings_ms["redact_annotations"] = _elapsed_ms(stage_started_at)
    logger.info(
        "pdf.pipeline.redact_annotations.done: elapsed_ms=%d annotation_ranges=%d output_bytes=%d",
        timings_ms["redact_annotations"],
        annotation_redaction_candidate_count,
        len(redacted_pdf),
    )
    normalized_pdf_text_detections = _strip_bounding_boxes_for_non_ocr_pdf_detections(
        analysis.scan_detections
    )
    combined_detections = [*normalized_pdf_text_detections, *image_redaction.scan_detections]
    source_text_by_id.update(image_redaction.source_text_by_id)
    overall_risk_score = max(analysis.overall_risk_score, image_redaction.overall_risk_score)
    text_redaction_count = sum(len(ranges) for ranges in redaction_ranges_by_page.values())
    annotation_redaction_count = sum(len(ranges) for ranges in annotation_ranges_by_source.values())
    image_redaction_metadata = image_redaction.metadata or {}
    pdf_modified = (
        bool(text_redaction_count)
        or bool(annotation_redaction_count)
        or bool(image_redaction_metadata.get("modified"))
    )
    timings_ms["total"] = _elapsed_ms(started_at)
    logger.info(
        "pdf.pipeline.done: total_ms=%d output_bytes=%d detections=%d text_redactions=%d "
        "annotation_redactions=%d modified=%s",
        timings_ms["total"],
        len(redacted_pdf),
        len(combined_detections),
        text_redaction_count,
        annotation_redaction_count,
        pdf_modified,
    )

    delivery_recommendation = recommend_pdf_delivery(
        file_size_bytes=len(pdf_bytes),
        page_count=preflight_profile.page_count,
        preflight_class=preflight_profile.preflight_class,
        scanned_candidate=preflight_profile.scanned_candidate,
        image_count=image_preflight.image_count,
        estimated_output_bytes=len(redacted_pdf),
    )

    return PdfShieldAnalysisResult(
        scan_detections=combined_detections,
        overall_risk_score=overall_risk_score,
        annotated_pdf_bytes=redacted_pdf,
        source_text_by_id=source_text_by_id,
        metadata={
            "pdf": {
                "file_size_bytes": len(pdf_bytes),
                "preflight_class": preflight_profile.preflight_class,
                "page_count": preflight_profile.page_count,
                "annotation_count": len(annotation_texts),
                "text_unit_count": len(text_unit_build.text_units),
                "text_char_count": preflight_profile.text_char_count,
                "pages_with_text": preflight_profile.pages_with_text,
                "annotation_text_char_count": sum(len(item.text or "") for item in annotation_texts),
                "image_count": int(image_redaction_metadata.get("image_count", image_preflight.image_count)),
                "image_bytes": int(image_redaction_metadata.get("image_bytes", image_preflight.image_bytes)),
                "pages_with_images": int(
                    image_redaction_metadata.get("pages_with_images", image_preflight.pages_with_images)
                ),
                "image_probe_errors": int(
                    image_redaction_metadata.get("image_probe_errors", image_preflight.image_probe_errors)
                ),
                "scanned_candidate": preflight_profile.scanned_candidate,
                "ocr_page_count": int(image_redaction_metadata.get("ocr_page_count", 0)),
                "chunk_count": text_unit_build.chunk_count,
                "scheduler_mode": text_unit_build.scheduler_mode,
                "text_redaction_count": text_redaction_count,
                "annotation_redaction_count": annotation_redaction_count,
                "modified": pdf_modified,
                "delivery": delivery_recommendation.to_dict(),
            },
            "pdf_image_ocr": image_redaction.metadata,
            "timings_ms": timings_ms,
        },
    )


def _pdf_image_redaction_dependencies() -> PdfImageRedactionDependencies:
    return PdfImageRedactionDependencies(
        analyze_jobs=analyze_pdf_ocr_jobs,
        ocr_runner=analyze_image_file_with_shield,
        blackout_page=_blackout_page,
        render_page=_render_pdf_page_to_png,
        replace_page=_replace_page_with_image,
        replace_embedded_image=_replace_page_image,
    )


def _redact_pdf_embedded_images(
    *,
    pdf_bytes: bytes,
    profile: ScanProfile,
    ocr_languages_by_page: dict[int, list[str]] | None = None,
    text_unit_progress_callback: Callable[[TextUnitProgressUpdate], None] | None = None,
) -> PdfImageRedactionResult:
    return redact_pdf_embedded_images(
        pdf_bytes=pdf_bytes,
        profile=profile,
        ocr_languages_by_page=ocr_languages_by_page,
        text_unit_progress_callback=text_unit_progress_callback,
        dependencies=_pdf_image_redaction_dependencies(),
    )


def _redact_scanned_pdf_pages(
    *,
    pdf_bytes: bytes,
    profile: ScanProfile,
    image_preflight: PdfImagePreflight,
    ocr_languages_by_page: dict[int, list[str]] | None = None,
    text_unit_progress_callback: Callable[[TextUnitProgressUpdate], None] | None = None,
) -> PdfImageRedactionResult:
    return redact_scanned_pdf_pages(
        pdf_bytes=pdf_bytes,
        profile=profile,
        image_preflight=image_preflight,
        ocr_languages_by_page=ocr_languages_by_page,
        text_unit_progress_callback=text_unit_progress_callback,
        dependencies=_pdf_image_redaction_dependencies(),
    )


def _empty_pdf_image_redaction(
    *,
    pdf_bytes: bytes,
    image_preflight: PdfImagePreflight,
    stage_skipped: str,
) -> PdfImageRedactionResult:
    return empty_pdf_image_redaction(
        pdf_bytes=pdf_bytes,
        image_preflight=image_preflight,
        stage_skipped=stage_skipped,
    )


def _embedded_image_ocr_skip_reason(preflight_profile: PdfPreflightProfile) -> str | None:
    if preflight_profile.image_count <= 0:
        return "no_embedded_images"
    if preflight_profile.preflight_class != "hybrid":
        return None

    pdf_ocr = get_shield_bundle().pdf_ocr
    hybrid_mode = pdf_ocr.hybrid_image_ocr_mode
    if hybrid_mode == "never":
        return "hybrid_image_ocr_disabled"
    if hybrid_mode == "always":
        return None
    if hybrid_mode == "auto":
        if preflight_profile.page_count <= 0 or preflight_profile.pages_with_text <= 0:
            return None
        text_page_ratio = preflight_profile.pages_with_text / preflight_profile.page_count
        chars_per_text_page = (
            preflight_profile.text_char_count / preflight_profile.pages_with_text
        )
        if (
            preflight_profile.text_char_count >= pdf_ocr.hybrid_image_ocr_min_text_chars
            and text_page_ratio >= pdf_ocr.hybrid_image_ocr_min_text_page_ratio
            and chars_per_text_page >= pdf_ocr.hybrid_image_ocr_min_chars_per_text_page
        ):
            return "hybrid_image_ocr_text_rich"
    return None


def _is_scanned_pdf_candidate(
    *,
    page_count: int,
    text_char_count: int,
    image_preflight: PdfImagePreflight,
) -> bool:
    if page_count <= 0 or text_char_count >= PDF_PREFLIGHT_TEXT_MIN_CHARS:
        return False
    required_image_pages = max(1, int((page_count * PDF_PREFLIGHT_SCANNED_PAGE_RATIO) + 0.999999))
    return image_preflight.pages_with_images >= required_image_pages


def _elapsed_ms(started_at: float) -> int:
    return max(0, int((time.perf_counter() - started_at) * 1000))


def _strip_bounding_boxes_for_non_ocr_pdf_detections(
    detections: list[ScanDetection],
) -> list[ScanDetection]:
    """Remove bbox-like metadata from non-OCR detections in PDF analysis output."""
    normalized: list[ScanDetection] = []
    for detection in detections:
        metadata = dict(detection.metadata or {})
        source_type = str(metadata.get("source_type") or "")
        if source_type == "pdf_image_ocr":
            normalized.append(detection)
            continue

        changed = False
        for key in tuple(metadata.keys()):
            if key in BOUNDING_BOX_METADATA_KEYS:
                metadata.pop(key, None)
                changed = True

        source_metadata = metadata.get("source_metadata")
        if isinstance(source_metadata, dict):
            filtered_source_metadata = {
                key: value for key, value in source_metadata.items() if key not in BOUNDING_BOX_METADATA_KEYS
            }
            if len(filtered_source_metadata) != len(source_metadata):
                metadata["source_metadata"] = filtered_source_metadata
                changed = True

        if not changed:
            normalized.append(detection)
            continue

        clone = detection.model_copy(deep=True)
        clone.metadata = metadata
        normalized.append(clone)

    return normalized

