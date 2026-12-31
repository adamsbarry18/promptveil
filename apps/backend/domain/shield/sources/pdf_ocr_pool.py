"""Bounded thread pool for parallel PDF image / page OCR analysis."""

from __future__ import annotations

import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from typing import Protocol

from core.cancellation import raise_if_cancelled
from core.logger import get_logger
from domain.shield.config import get_shield_bundle
from domain.shield.core.concurrency import cap_parallel_workers
from domain.shield.core.models import ScanProfile
from domain.shield.processing.analysis import TextUnitProgressUpdate
from domain.shield.sources.image_file_source import (
    ImageFileShieldAnalysisResult,
    analyze_image_file_with_shield,
)

logger = get_logger("shield.pdf")


@dataclass(frozen=True)
class PdfOcrJob:
    job_key: str
    image_bytes: bytes
    source_id: str
    metadata: dict[str, object] = field(default_factory=dict)


type PdfOcrResult = ImageFileShieldAnalysisResult | ValueError


class OcrRunner(Protocol):
    def __call__(
        self,
        *,
        profile: ScanProfile,
        image_bytes: bytes,
        source_id: str,
        ocr_languages: list[str],
        text_unit_progress_callback: Callable[[TextUnitProgressUpdate], None] | None,
    ) -> ImageFileShieldAnalysisResult: ...


def analyze_pdf_ocr_jobs(
    jobs: list[PdfOcrJob],
    *,
    profile: ScanProfile,
    text_unit_progress_callback: Callable[[TextUnitProgressUpdate], None] | None = None,
    max_workers: int | None = None,
    min_parallel_jobs: int | None = None,
    batch_size: int | None = None,
    ocr_runner: OcrRunner = analyze_image_file_with_shield,
) -> dict[str, PdfOcrResult]:
    """Run OCR+scan for each job; returns ``job_key`` -> analysis result or ``ValueError``."""
    if not jobs:
        return {}

    pdf_ocr = get_shield_bundle().pdf_ocr
    resolved_max_workers = pdf_ocr.ocr_max_workers if max_workers is None else max_workers
    resolved_min_parallel_jobs = (
        pdf_ocr.ocr_parallel_min_jobs if min_parallel_jobs is None else min_parallel_jobs
    )
    resolved_batch_size = pdf_ocr.ocr_batch_size if batch_size is None else batch_size

    normalized_batch_size = max(1, int(resolved_batch_size or 1))
    total_batches = (len(jobs) + normalized_batch_size - 1) // normalized_batch_size
    results: dict[str, PdfOcrResult] = {}
    for batch_index, start in enumerate(range(0, len(jobs), normalized_batch_size), start=1):
        raise_if_cancelled()
        batch = jobs[start : start + normalized_batch_size]
        results.update(
            _analyze_pdf_ocr_job_batch(
                batch,
                profile=profile,
                text_unit_progress_callback=text_unit_progress_callback,
                max_workers=resolved_max_workers,
                min_parallel_jobs=resolved_min_parallel_jobs,
                ocr_runner=ocr_runner,
                batch_index=batch_index,
                total_batches=total_batches,
            )
        )
    return results


def _analyze_pdf_ocr_job_batch(
    jobs: list[PdfOcrJob],
    *,
    profile: ScanProfile,
    text_unit_progress_callback: Callable[[TextUnitProgressUpdate], None] | None,
    max_workers: int,
    min_parallel_jobs: int,
    ocr_runner: OcrRunner,
    batch_index: int,
    total_batches: int,
) -> dict[str, PdfOcrResult]:
    started_at = time.perf_counter()
    parallel_enabled = len(jobs) >= min_parallel_jobs and max_workers > 1
    logger.info(
        "pdf.ocr.batch.start: batch=%d/%d jobs=%d parallel=%s max_workers=%d min_parallel_jobs=%d",
        batch_index,
        total_batches,
        len(jobs),
        parallel_enabled,
        max_workers,
        min_parallel_jobs,
    )

    results: dict[str, PdfOcrResult] = {}
    workers = 1
    if not parallel_enabled:
        for job in jobs:
            raise_if_cancelled()
            results[job.job_key] = _safe_run_pdf_ocr_job(
                job,
                profile=profile,
                text_unit_progress_callback=text_unit_progress_callback,
                ocr_runner=ocr_runner,
            )
    else:
        max_concurrent_ocr = get_shield_bundle().concurrency.max_concurrent_ocr
        workers_requested = min(max_workers, len(jobs), max_concurrent_ocr)
        workers, release_cpu_workers = cap_parallel_workers(workers_requested)
        try:
            with ThreadPoolExecutor(max_workers=workers) as executor:
                future_by_key = {
                    executor.submit(
                        _safe_run_pdf_ocr_job,
                        job,
                        profile=profile,
                        text_unit_progress_callback=text_unit_progress_callback,
                        ocr_runner=ocr_runner,
                    ): job.job_key
                    for job in jobs
                }
                for future in as_completed(future_by_key):
                    job_key = future_by_key[future]
                    results[job_key] = future.result()
        finally:
            release_cpu_workers()
    logger.info(
        "pdf.ocr.batch.done: batch=%d/%d jobs=%d workers=%d elapsed_ms=%d errors=%d",
        batch_index,
        total_batches,
        len(jobs),
        workers,
        _elapsed_ms(started_at),
        sum(1 for result in results.values() if isinstance(result, ValueError)),
    )
    return results


def _safe_run_pdf_ocr_job(
    job: PdfOcrJob,
    *,
    profile: ScanProfile,
    text_unit_progress_callback: Callable[[TextUnitProgressUpdate], None] | None,
    ocr_runner: OcrRunner,
) -> PdfOcrResult:
    raise_if_cancelled()
    started_at = time.perf_counter()
    metadata = job.metadata or {}
    logger.info(
        "pdf.ocr.job.start: job_key=%s source_id=%s stage=%s page=%s image_index=%s image_key=%s "
        "bytes=%d width=%s height=%s pixels=%s rect=%s requested_languages=%s",
        job.job_key,
        job.source_id,
        metadata.get("stage"),
        metadata.get("page_number"),
        metadata.get("image_index"),
        metadata.get("image_key"),
        len(job.image_bytes),
        metadata.get("width"),
        metadata.get("height"),
        metadata.get("pixels"),
        metadata.get("rect"),
        metadata.get("ocr_languages"),
    )
    try:
        result = _run_pdf_ocr_job(
            job,
            profile=profile,
            text_unit_progress_callback=text_unit_progress_callback,
            ocr_runner=ocr_runner,
        )
    except ValueError as exc:
        logger.warning(
            "pdf.ocr.job.error: job_key=%s source_id=%s elapsed_ms=%d error=%s",
            job.job_key,
            job.source_id,
            _elapsed_ms(started_at),
            str(exc),
        )
        return exc

    ocr_metadata = result.ocr_metadata
    logger.info(
        "pdf.ocr.job.done: job_key=%s source_id=%s elapsed_ms=%d ocr_chars=%d ocr_words=%d "
        "ocr_avg_conf=%s detections=%d violations=%d redaction_boxes=%d sanitized_bytes=%d "
        "languages_used=%s decode_ms=%s tesseract_ms=%s policy_scan_ms=%s redaction_ms=%s encode_ms=%s",
        job.job_key,
        job.source_id,
        _elapsed_ms(started_at),
        _analysis_ocr_chars(result),
        int(ocr_metadata.get("ocr_word_count") or 0),
        ocr_metadata.get("ocr_confidence_avg"),
        len(result.scan_detections),
        len(result.scan_detections),
        len(result.redaction_boxes),
        len(result.sanitized_image_bytes),
        ocr_metadata.get("ocr_languages_used"),
        ocr_metadata.get("decode_elapsed_ms"),
        ocr_metadata.get("ocr_elapsed_ms"),
        ocr_metadata.get("policy_scan_elapsed_ms"),
        ocr_metadata.get("redaction_elapsed_ms"),
        ocr_metadata.get("encode_elapsed_ms"),
    )
    return result


def _run_pdf_ocr_job(
    job: PdfOcrJob,
    *,
    profile: ScanProfile,
    text_unit_progress_callback: Callable[[TextUnitProgressUpdate], None] | None,
    ocr_runner: OcrRunner,
) -> ImageFileShieldAnalysisResult:
    raw_ocr_languages = job.metadata.get("ocr_languages")
    ocr_languages = (
        [str(language) for language in raw_ocr_languages] if isinstance(raw_ocr_languages, list) else []
    )
    return ocr_runner(
        profile=profile,
        image_bytes=job.image_bytes,
        source_id=job.source_id,
        ocr_languages=ocr_languages,
        text_unit_progress_callback=text_unit_progress_callback,
    )


def _elapsed_ms(started_at: float) -> int:
    return max(0, int((time.perf_counter() - started_at) * 1000))


def _analysis_ocr_chars(result: ImageFileShieldAnalysisResult) -> int:
    raw_count = result.ocr_metadata.get("ocr_char_count")
    if isinstance(raw_count, int):
        return raw_count
    return len(result.ocr_text)
