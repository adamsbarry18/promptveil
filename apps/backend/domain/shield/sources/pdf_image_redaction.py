from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from hashlib import sha256
from io import BytesIO
from typing import Any, Protocol

from pypdf import PdfReader, PdfWriter
from pypdf.generic import ContentStream

from core.cancellation import raise_if_cancelled
from core.logger import get_logger
from domain.shield.config import get_shield_bundle
from domain.shield.core.models import ScanProfile
from domain.shield.processing.analysis import TextUnitProgressUpdate
from domain.shield.scanners.base import ScanDetection
from domain.shield.sources.image_file_source import analyze_image_file_with_shield
from domain.shield.sources.pdf_ocr_pool import (
    OcrRunner,
    PdfOcrJob,
    PdfOcrResult,
    analyze_pdf_ocr_jobs,
)
from domain.shield.sources.pdf_text_source import PdfImagePreflight
from domain.shield.sources.pdf_visual_redaction import (
    blackout_page,
    render_pdf_page_to_png,
    replace_page_with_image,
)

logger = get_logger("shield.pdf")
type Rect = tuple[float, float, float, float]
type Matrix = tuple[float, float, float, float, float, float]


class PdfOcrBatchAnalyzer(Protocol):
    def __call__(
        self,
        jobs: list[PdfOcrJob],
        *,
        profile: ScanProfile,
        text_unit_progress_callback: Callable[[TextUnitProgressUpdate], None] | None,
        ocr_runner: OcrRunner,
    ) -> dict[str, PdfOcrResult]: ...


class PdfPageBlackout(Protocol):
    def __call__(self, *, page: Any, writer: PdfWriter) -> bool: ...


class PdfPageRenderer(Protocol):
    def __call__(self, *, pdf_bytes: bytes, page_number: int, dpi: int = 220) -> bytes | None: ...


class PdfPageReplacer(Protocol):
    def __call__(self, *, page: Any, writer: PdfWriter, image_bytes: bytes) -> bool: ...


class PdfEmbeddedImageReplacer(Protocol):
    def __call__(self, *, page: Any, image_key: object, image_bytes: bytes) -> bool: ...


@dataclass(frozen=True)
class PdfEmbeddedImageWorkItem:
    page_index: int
    image_key: object
    image_bytes: bytes
    source_id: str
    image_hash: str


@dataclass(frozen=True)
class PdfScannedPageWorkItem:
    page_index: int
    page_number: int
    source_id: str


@dataclass(frozen=True)
class PdfImageRedactionResult:
    pdf_bytes: bytes
    scan_detections: list[ScanDetection]
    overall_risk_score: float
    source_text_by_id: dict[str, str]
    metadata: dict[str, Any]


@dataclass(frozen=True)
class PdfImageRedactionDependencies:
    analyze_jobs: PdfOcrBatchAnalyzer = analyze_pdf_ocr_jobs
    ocr_runner: OcrRunner = analyze_image_file_with_shield
    blackout_page: PdfPageBlackout = blackout_page
    render_page: PdfPageRenderer = render_pdf_page_to_png
    replace_page: PdfPageReplacer = replace_page_with_image
    replace_embedded_image: PdfEmbeddedImageReplacer = field(default_factory=lambda: replace_embedded_image)


def redact_pdf_embedded_images(
    *,
    pdf_bytes: bytes,
    profile: ScanProfile,
    ocr_languages_by_page: dict[int, list[str]] | None = None,
    text_unit_progress_callback: Callable[[TextUnitProgressUpdate], None] | None = None,
    dependencies: PdfImageRedactionDependencies | None = None,
) -> PdfImageRedactionResult:
    dependencies = dependencies or PdfImageRedactionDependencies()
    pdf_ocr = get_shield_bundle().pdf_ocr
    reader = PdfReader(BytesIO(pdf_bytes))
    writer = PdfWriter()
    writer.append_pages_from_reader(reader)
    scan_detections: list[ScanDetection] = []
    source_text_by_id: dict[str, str] = {}
    overall_risk_score = 0.0
    has_replacement = False
    metrics: dict[str, Any] = {
        "image_count": 0,
        "image_bytes": 0,
        "pages_with_images": 0,
        "image_probe_errors": 0,
        "ocr_page_count": 0,
        "images_ocr_analyzed": 0,
        "unique_images": 0,
        "duplicate_images_reused": 0,
        "skipped_images": 0,
        "skip_reasons": {},
        "ocr_errors": 0,
        "images_replaced": 0,
        "pages_blacked_out": 0,
        "ocr_elapsed_ms": 0,
        "image_inventory_elapsed_ms": 0,
        "image_extract_elapsed_ms": 0,
        "image_apply_elapsed_ms": 0,
        "write_elapsed_ms": 0,
        "ocr_parallel_workers": 0,
        "ocr_batches": 0,
        "ocr_batch_size": pdf_ocr.ocr_batch_size,
        "modified": False,
    }
    pending_work_items: list[PdfEmbeddedImageWorkItem] = []
    pending_ocr_jobs_by_hash: dict[str, PdfOcrJob] = {}
    image_analysis_by_hash: dict[str, PdfOcrResult] = {}
    hashes_applied: set[str] = set()

    def apply_image_analysis(work_item: PdfEmbeddedImageWorkItem) -> None:
        nonlocal has_replacement, overall_risk_score
        page = writer.pages[work_item.page_index]
        page_requires_blackout = False
        if work_item.image_hash in hashes_applied:
            metrics["duplicate_images_reused"] += 1
        else:
            hashes_applied.add(work_item.image_hash)

        image_analysis = image_analysis_by_hash.get(work_item.image_hash)
        if isinstance(image_analysis, ValueError) or image_analysis is None:
            metrics["ocr_errors"] += 1
            fallback_blackout = build_full_blackout_image(work_item.image_bytes)
            if fallback_blackout and dependencies.replace_embedded_image(
                page=page,
                image_key=work_item.image_key,
                image_bytes=fallback_blackout,
            ):
                has_replacement = True
                metrics["images_replaced"] += 1
            else:
                page_requires_blackout = True
            if page_requires_blackout:
                dependencies.blackout_page(page=page, writer=writer)
                has_replacement = True
                metrics["pages_blacked_out"] += 1
            return

        if not image_analysis.scan_detections:
            return

        source_text_by_id[work_item.source_id] = image_analysis.ocr_text
        overall_risk_score = max(overall_risk_score, image_analysis.overall_risk_score)
        scan_detections.extend(
            normalize_pdf_image_detections(
                detections=image_analysis.scan_detections,
                source_id=work_item.source_id,
                page_number=work_item.page_index + 1,
            )
        )

        sanitized_image_bytes = image_analysis.sanitized_image_bytes
        if not sanitized_image_bytes:
            page_requires_blackout = True
        elif dependencies.replace_embedded_image(
            page=page,
            image_key=work_item.image_key,
            image_bytes=sanitized_image_bytes,
        ):
            has_replacement = True
            metrics["images_replaced"] += 1
        else:
            page_requires_blackout = True

        if page_requires_blackout:
            dependencies.blackout_page(page=page, writer=writer)
            has_replacement = True
            metrics["pages_blacked_out"] += 1

    def flush_pending_ocr_jobs() -> None:
        if not pending_work_items:
            return
        jobs = list(pending_ocr_jobs_by_hash.values())
        if jobs:
            ocr_started_at = time.perf_counter()
            image_analysis_by_hash.update(
                dependencies.analyze_jobs(
                    jobs,
                    profile=profile,
                    text_unit_progress_callback=text_unit_progress_callback,
                    ocr_runner=dependencies.ocr_runner,
                )
            )
            metrics["ocr_elapsed_ms"] += _elapsed_ms(ocr_started_at)
            metrics["images_ocr_analyzed"] += len(jobs)
            metrics["ocr_batches"] += 1
            if len(jobs) >= pdf_ocr.ocr_parallel_min_jobs and pdf_ocr.ocr_max_workers > 1:
                metrics["ocr_parallel_workers"] = max(
                    int(metrics["ocr_parallel_workers"]),
                    min(pdf_ocr.ocr_max_workers, len(jobs)),
                )
        for work_item in pending_work_items:
            apply_started_at = time.perf_counter()
            apply_image_analysis(work_item)
            metrics["image_apply_elapsed_ms"] += _elapsed_ms(apply_started_at)
        pending_work_items.clear()
        pending_ocr_jobs_by_hash.clear()

    for page_index, page in enumerate(writer.pages):
        raise_if_cancelled()
        inventory_started_at = time.perf_counter()
        try:
            image_items = list(page.images.items())
        except Exception:
            metrics["image_inventory_elapsed_ms"] += _elapsed_ms(inventory_started_at)
            metrics["image_probe_errors"] += 1
            continue
        inventory_elapsed_ms = _elapsed_ms(inventory_started_at)
        metrics["image_inventory_elapsed_ms"] += inventory_elapsed_ms
        if image_items:
            metrics["pages_with_images"] += 1
        logger.info(
            "pdf.ocr.embedded.page_inventory: page=%d image_occurrences=%d elapsed_ms=%d",
            page_index + 1,
            len(image_items),
            inventory_elapsed_ms,
        )

        image_rects_by_key = estimate_pdf_page_image_rects(page=page, writer=writer)
        for image_index, (image_key, image_file) in enumerate(image_items, start=1):
            raise_if_cancelled()
            extract_started_at = time.perf_counter()
            image_data = getattr(image_file, "data", None)
            extract_elapsed_ms = _elapsed_ms(extract_started_at)
            metrics["image_extract_elapsed_ms"] += extract_elapsed_ms
            if not isinstance(image_data, (bytes, bytearray)) or not image_data:
                continue

            image_bytes = bytes(image_data)
            metrics["image_count"] += 1
            metrics["image_bytes"] += len(image_bytes)
            image_size = probe_image_size(image_bytes)
            rect = first_pdf_image_rect(
                image_rects_by_key=image_rects_by_key,
                image_key=image_key,
            )
            skip_reason = pdf_image_ocr_skip_reason(image_bytes)
            if skip_reason:
                metrics["skipped_images"] += 1
                _increment_counter(metrics["skip_reasons"], skip_reason)
                logger.info(
                    "pdf.ocr.embedded.skip: page=%d image_index=%d image_key=%s reason=%s "
                    "bytes=%d width=%s height=%s pixels=%s rect=%s",
                    page_index + 1,
                    image_index,
                    image_key_to_source_id(image_key),
                    skip_reason,
                    len(image_bytes),
                    image_size[0] if image_size else None,
                    image_size[1] if image_size else None,
                    (image_size[0] * image_size[1]) if image_size else None,
                    round_rect(rect) if rect else None,
                )
                continue

            image_key_id = image_key_to_source_id(image_key)
            source_id = f"page:{page_index + 1}:image:{image_key_id}"
            image_hash = sha256(image_bytes).hexdigest()
            duplicate_image = image_hash in image_analysis_by_hash or image_hash in pending_ocr_jobs_by_hash
            logger.info(
                "pdf.ocr.embedded.image_discovered: page=%d image_index=%d image_key=%s "
                "bytes=%d width=%s height=%s rect=%s hash=%s duplicate=%s extract_ms=%d",
                page_index + 1,
                image_index,
                image_key_id,
                len(image_bytes),
                image_size[0] if image_size else None,
                image_size[1] if image_size else None,
                round_rect(rect) if rect else None,
                image_hash[:12],
                duplicate_image,
                extract_elapsed_ms,
            )
            work_item = PdfEmbeddedImageWorkItem(
                page_index=page_index,
                image_key=image_key,
                image_bytes=image_bytes,
                source_id=source_id,
                image_hash=image_hash,
            )
            if image_hash in image_analysis_by_hash:
                apply_started_at = time.perf_counter()
                apply_image_analysis(work_item)
                metrics["image_apply_elapsed_ms"] += _elapsed_ms(apply_started_at)
                continue

            if image_hash not in pending_ocr_jobs_by_hash:
                metrics["unique_images"] += 1
                pending_ocr_jobs_by_hash[image_hash] = PdfOcrJob(
                    job_key=image_hash,
                    image_bytes=image_bytes,
                    source_id=source_id,
                    metadata=build_pdf_ocr_job_metadata(
                        stage="embedded_image",
                        page_number=page_index + 1,
                        image_index=image_index,
                        image_key=image_key_id,
                        image_bytes=image_bytes,
                        image_size=image_size,
                        rect=rect,
                        image_hash=image_hash,
                        ocr_languages=(ocr_languages_by_page or {}).get(page_index + 1, []),
                    ),
                )
            pending_work_items.append(work_item)
            if len(pending_ocr_jobs_by_hash) >= pdf_ocr.ocr_batch_size:
                flush_pending_ocr_jobs()

    flush_pending_ocr_jobs()
    if not has_replacement:
        return PdfImageRedactionResult(
            pdf_bytes=pdf_bytes,
            scan_detections=scan_detections,
            overall_risk_score=overall_risk_score,
            source_text_by_id=source_text_by_id,
            metadata=metrics,
        )

    metrics["modified"] = True
    write_started_at = time.perf_counter()
    output = BytesIO()
    writer.write(output)
    metrics["write_elapsed_ms"] = _elapsed_ms(write_started_at)
    return PdfImageRedactionResult(
        pdf_bytes=output.getvalue(),
        scan_detections=scan_detections,
        overall_risk_score=overall_risk_score,
        source_text_by_id=source_text_by_id,
        metadata=metrics,
    )


def redact_scanned_pdf_pages(
    *,
    pdf_bytes: bytes,
    profile: ScanProfile,
    image_preflight: PdfImagePreflight,
    ocr_languages_by_page: dict[int, list[str]] | None = None,
    text_unit_progress_callback: Callable[[TextUnitProgressUpdate], None] | None = None,
    dependencies: PdfImageRedactionDependencies | None = None,
) -> PdfImageRedactionResult:
    dependencies = dependencies or PdfImageRedactionDependencies()
    pdf_ocr = get_shield_bundle().pdf_ocr
    reader = PdfReader(BytesIO(pdf_bytes))
    writer = PdfWriter()
    writer.append_pages_from_reader(reader)
    scan_detections: list[ScanDetection] = []
    source_text_by_id: dict[str, str] = {}
    overall_risk_score = 0.0
    has_replacement = False
    metrics: dict[str, Any] = {
        "stage": "scanned_page_ocr",
        "image_count": image_preflight.image_count,
        "image_bytes": image_preflight.image_bytes,
        "pages_with_images": image_preflight.pages_with_images,
        "image_probe_errors": image_preflight.image_probe_errors,
        "ocr_page_count": 0,
        "render_errors": 0,
        "ocr_errors": 0,
        "pages_replaced": 0,
        "pages_blacked_out": 0,
        "ocr_elapsed_ms": 0,
        "render_elapsed_ms": 0,
        "write_elapsed_ms": 0,
        "images_ocr_analyzed": 0,
        "duplicate_images_reused": 0,
        "skipped_images": 0,
        "skip_reasons": {},
        "images_replaced": 0,
        "ocr_parallel_workers": 0,
        "ocr_batches": 0,
        "ocr_batch_size": pdf_ocr.ocr_batch_size,
        "modified": False,
    }
    pending_page_work_items: list[PdfScannedPageWorkItem] = []
    pending_page_jobs: list[PdfOcrJob] = []

    def apply_page_analysis(
        *,
        work_item: PdfScannedPageWorkItem,
        analysis_by_page: dict[str, PdfOcrResult],
    ) -> None:
        nonlocal has_replacement, overall_risk_score
        page = writer.pages[work_item.page_index]
        analysis = analysis_by_page.get(str(work_item.page_number))
        if isinstance(analysis, ValueError) or analysis is None:
            metrics["ocr_errors"] += 1
            dependencies.blackout_page(page=page, writer=writer)
            has_replacement = True
            metrics["pages_blacked_out"] += 1
            return
        if not analysis.scan_detections:
            return

        source_text_by_id[work_item.source_id] = analysis.ocr_text
        overall_risk_score = max(overall_risk_score, analysis.overall_risk_score)
        scan_detections.extend(
            normalize_pdf_image_detections(
                detections=analysis.scan_detections,
                source_id=work_item.source_id,
                page_number=work_item.page_number,
            )
        )

        sanitized_image_bytes = analysis.sanitized_image_bytes
        if sanitized_image_bytes:
            if dependencies.replace_page(
                page=page,
                writer=writer,
                image_bytes=sanitized_image_bytes,
            ):
                has_replacement = True
                metrics["pages_replaced"] += 1
                return
        dependencies.blackout_page(page=page, writer=writer)
        has_replacement = True
        metrics["pages_blacked_out"] += 1

    def flush_pending_page_jobs() -> None:
        if not pending_page_jobs:
            return
        ocr_started_at = time.perf_counter()
        analysis_by_page = dependencies.analyze_jobs(
            pending_page_jobs,
            profile=profile,
            text_unit_progress_callback=text_unit_progress_callback,
            ocr_runner=dependencies.ocr_runner,
        )
        metrics["ocr_elapsed_ms"] += _elapsed_ms(ocr_started_at)
        metrics["images_ocr_analyzed"] += len(pending_page_jobs)
        metrics["ocr_batches"] += 1
        if len(pending_page_jobs) >= pdf_ocr.ocr_parallel_min_jobs and pdf_ocr.ocr_max_workers > 1:
            metrics["ocr_parallel_workers"] = max(
                int(metrics["ocr_parallel_workers"]),
                min(pdf_ocr.ocr_max_workers, len(pending_page_jobs)),
            )
        for work_item in pending_page_work_items:
            apply_page_analysis(work_item=work_item, analysis_by_page=analysis_by_page)
        pending_page_jobs.clear()
        pending_page_work_items.clear()

    for page_index, page in enumerate(writer.pages):
        raise_if_cancelled()
        page_number = page_index + 1
        render_started_at = time.perf_counter()
        rendered_page_bytes = dependencies.render_page(
            pdf_bytes=pdf_bytes,
            page_number=page_number,
        )
        render_elapsed_ms = _elapsed_ms(render_started_at)
        metrics["render_elapsed_ms"] += render_elapsed_ms
        if not rendered_page_bytes:
            metrics["render_errors"] += 1
            logger.warning(
                "pdf.ocr.scanned_page.render_error: page=%d elapsed_ms=%d",
                page_number,
                render_elapsed_ms,
            )
            dependencies.blackout_page(page=page, writer=writer)
            has_replacement = True
            metrics["pages_blacked_out"] += 1
            continue

        source_id = f"page:{page_number}:ocr_page"
        image_size = probe_image_size(rendered_page_bytes)
        page_rect = page_media_box_rect(page)
        logger.info(
            "pdf.ocr.scanned_page.rendered: page=%d bytes=%d width=%s height=%s pixels=%s "
            "rect=%s elapsed_ms=%d",
            page_number,
            len(rendered_page_bytes),
            image_size[0] if image_size else None,
            image_size[1] if image_size else None,
            (image_size[0] * image_size[1]) if image_size else None,
            round_rect(page_rect) if page_rect else None,
            render_elapsed_ms,
        )
        pending_page_work_items.append(
            PdfScannedPageWorkItem(
                page_index=page_index,
                page_number=page_number,
                source_id=source_id,
            )
        )
        pending_page_jobs.append(
            PdfOcrJob(
                job_key=str(page_number),
                image_bytes=rendered_page_bytes,
                source_id=source_id,
                metadata=build_pdf_ocr_job_metadata(
                    stage="scanned_page",
                    page_number=page_number,
                    image_index=None,
                    image_key="page_render",
                    image_bytes=rendered_page_bytes,
                    image_size=image_size,
                    rect=page_rect,
                    image_hash=sha256(rendered_page_bytes).hexdigest(),
                    ocr_languages=(ocr_languages_by_page or {}).get(page_number, []),
                ),
            )
        )
        metrics["ocr_page_count"] += 1
        if len(pending_page_jobs) >= pdf_ocr.ocr_batch_size:
            flush_pending_page_jobs()

    flush_pending_page_jobs()
    if not has_replacement:
        return PdfImageRedactionResult(
            pdf_bytes=pdf_bytes,
            scan_detections=scan_detections,
            overall_risk_score=overall_risk_score,
            source_text_by_id=source_text_by_id,
            metadata=metrics,
        )

    metrics["modified"] = True
    write_started_at = time.perf_counter()
    output = BytesIO()
    writer.write(output)
    metrics["write_elapsed_ms"] = _elapsed_ms(write_started_at)
    return PdfImageRedactionResult(
        pdf_bytes=output.getvalue(),
        scan_detections=scan_detections,
        overall_risk_score=overall_risk_score,
        source_text_by_id=source_text_by_id,
        metadata=metrics,
    )


def empty_pdf_image_redaction(
    *,
    pdf_bytes: bytes,
    image_preflight: PdfImagePreflight,
    stage_skipped: str,
) -> PdfImageRedactionResult:
    return PdfImageRedactionResult(
        pdf_bytes=pdf_bytes,
        scan_detections=[],
        overall_risk_score=0.0,
        source_text_by_id={},
        metadata={
            "image_count": image_preflight.image_count,
            "image_bytes": image_preflight.image_bytes,
            "pages_with_images": image_preflight.pages_with_images,
            "image_probe_errors": image_preflight.image_probe_errors,
            "ocr_page_count": 0,
            "images_ocr_analyzed": 0,
            "duplicate_images_reused": 0,
            "skipped_images": 0,
            "skip_reasons": {},
            "ocr_errors": 0,
            "images_replaced": 0,
            "pages_blacked_out": 0,
            "ocr_elapsed_ms": 0,
            "render_elapsed_ms": 0,
            "write_elapsed_ms": 0,
            "ocr_batches": 0,
            "ocr_batch_size": get_shield_bundle().pdf_ocr.ocr_batch_size,
            "modified": False,
            "stage_skipped": stage_skipped,
        },
    )


def build_pdf_ocr_job_metadata(
    *,
    stage: str,
    page_number: int,
    image_index: int | None,
    image_key: str,
    image_bytes: bytes,
    image_size: tuple[int, int] | None,
    rect: Rect | None,
    image_hash: str,
    ocr_languages: list[str] | None = None,
) -> dict[str, object]:
    width = image_size[0] if image_size else None
    height = image_size[1] if image_size else None
    return {
        "stage": stage,
        "page_number": page_number,
        "image_index": image_index,
        "image_key": image_key,
        "bytes": len(image_bytes),
        "width": width,
        "height": height,
        "pixels": (width * height) if width and height else None,
        "rect": round_rect(rect) if rect else None,
        "image_hash": image_hash[:12],
        "ocr_languages": list(ocr_languages or []),
    }


def estimate_pdf_page_image_rects(*, page: Any, writer: PdfWriter) -> dict[str, list[Rect]]:
    contents = page.get_contents()
    if contents is None:
        return {}
    try:
        content_stream = ContentStream(contents, writer)
    except Exception:
        return {}

    rects_by_key: dict[str, list[Rect]] = {}
    ctm: Matrix = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
    stack: list[Matrix] = []
    for operands, operator in content_stream.operations:
        if operator == b"q":
            stack.append(ctm)
            continue
        if operator == b"Q":
            ctm = stack.pop() if stack else (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
            continue
        if operator == b"cm" and len(operands) >= 6:
            try:
                matrix: Matrix = (
                    float(operands[0]),
                    float(operands[1]),
                    float(operands[2]),
                    float(operands[3]),
                    float(operands[4]),
                    float(operands[5]),
                )
            except (TypeError, ValueError):
                continue
            ctm = multiply_pdf_matrix(ctm, matrix)
            continue
        if operator != b"Do" or not operands:
            continue
        image_name = str(operands[0])
        rect = rect_from_pdf_matrix(ctm)
        for key in {image_name, image_name.lstrip("/")}:
            rects_by_key.setdefault(key, []).append(rect)
    return rects_by_key


def first_pdf_image_rect(
    *,
    image_rects_by_key: dict[str, list[Rect]],
    image_key: object,
) -> Rect | None:
    for candidate in image_key_candidates(image_key):
        rects = image_rects_by_key.get(candidate)
        if rects:
            return rects[0]
    return None


def image_key_candidates(image_key: object) -> tuple[str, ...]:
    if isinstance(image_key, tuple):
        parts = [str(part).lstrip("/") for part in image_key]
        candidates = list(parts)
        if parts:
            candidates.extend((f"/{parts[-1]}", "/".join(parts)))
        return tuple(dict.fromkeys(candidate for candidate in candidates if candidate))
    key = str(image_key)
    stripped = key.lstrip("/")
    return tuple(dict.fromkeys((key, stripped, f"/{stripped}"))) if stripped else (key,)


def multiply_pdf_matrix(
    left: Matrix,
    right: Matrix,
) -> Matrix:
    a1, b1, c1, d1, e1, f1 = left
    a2, b2, c2, d2, e2, f2 = right
    return (
        (a1 * a2) + (c1 * b2),
        (b1 * a2) + (d1 * b2),
        (a1 * c2) + (c1 * d2),
        (b1 * c2) + (d1 * d2),
        (a1 * e2) + (c1 * f2) + e1,
        (b1 * e2) + (d1 * f2) + f1,
    )


def rect_from_pdf_matrix(matrix: Matrix) -> Rect:
    a, b, c, d, e, f = matrix
    points = (
        (e, f),
        (a + e, b + f),
        (c + e, d + f),
        (a + c + e, b + d + f),
    )
    xs = [point[0] for point in points]
    ys = [point[1] for point in points]
    return (min(xs), min(ys), max(xs), max(ys))


def page_media_box_rect(page: Any) -> Rect | None:
    try:
        media_box = page.mediabox
        return (
            float(media_box.left),
            float(media_box.bottom),
            float(media_box.right),
            float(media_box.top),
        )
    except Exception:
        return None


def round_rect(rect: Rect) -> tuple[float, float, float, float]:
    left, bottom, right, top = rect
    return (
        round(left, 2),
        round(bottom, 2),
        round(right, 2),
        round(top, 2),
    )


def pdf_image_ocr_skip_reason(image_bytes: bytes) -> str | None:
    pdf_ocr = get_shield_bundle().pdf_ocr
    if pdf_ocr.image_ocr_min_bytes <= 0 or pdf_ocr.image_ocr_min_pixels <= 0:
        return None
    if len(image_bytes) > pdf_ocr.image_ocr_min_bytes:
        return None
    image_size = probe_image_size(image_bytes)
    if image_size is None:
        return None
    width, height = image_size
    if width <= 0 or height <= 0:
        return "invalid_dimensions"
    if width * height <= pdf_ocr.image_ocr_min_pixels:
        return "tiny_image"
    return None


def probe_image_size(image_bytes: bytes) -> tuple[int, int] | None:
    try:
        from PIL import Image
    except ModuleNotFoundError:
        return None
    try:
        with Image.open(BytesIO(image_bytes)) as image:
            return int(image.width), int(image.height)
    except Exception:
        return None


def replace_embedded_image(*, page: Any, image_key: object, image_bytes: bytes) -> bool:
    try:
        from PIL import Image
    except ModuleNotFoundError:
        return False
    try:
        image_ref = page.images[image_key]
        with Image.open(BytesIO(image_bytes)) as image:
            image_ref.replace(image)
        return True
    except Exception:
        return False


def build_full_blackout_image(image_bytes: bytes) -> bytes | None:
    try:
        from PIL import Image
    except ModuleNotFoundError:
        return None
    try:
        with Image.open(BytesIO(image_bytes)) as image:
            mode = "RGBA" if image.mode == "RGBA" else "RGB"
            blackout_color = (0, 0, 0, 255) if mode == "RGBA" else (0, 0, 0)
            black = Image.new(mode, image.size, blackout_color)
            output = BytesIO()
            black.save(output, format="PNG", optimize=True)
            return output.getvalue()
    except Exception:
        return None


def normalize_pdf_image_detections(
    *,
    detections: list[ScanDetection],
    source_id: str,
    page_number: int,
) -> list[ScanDetection]:
    normalized: list[ScanDetection] = []
    for detection in detections:
        clone = detection.model_copy(deep=True)
        metadata = dict(clone.metadata or {})
        source_metadata_raw = metadata.get("source_metadata")
        source_metadata = source_metadata_raw.copy() if isinstance(source_metadata_raw, dict) else {}
        source_metadata.setdefault("page_number", page_number)
        metadata["source_metadata"] = source_metadata
        metadata["page_number"] = page_number
        metadata["source_type"] = "pdf_image_ocr"
        metadata["source_id"] = source_id
        clone.metadata = metadata
        normalized.append(clone)
    return normalized


def image_key_to_source_id(image_key: object) -> str:
    if isinstance(image_key, tuple):
        return "/".join(str(part).lstrip("/") for part in image_key)
    return str(image_key).lstrip("/")


def _elapsed_ms(started_at: float) -> int:
    return max(0, int((time.perf_counter() - started_at) * 1000))


def _increment_counter(counter: dict[str, int], key: str) -> None:
    counter[key] = int(counter.get(key, 0)) + 1
