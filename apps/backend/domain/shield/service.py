import asyncio
import inspect
import time
from collections.abc import Callable
from typing import Any

from core.json_types import JsonObject, JsonValue
from core.sse import ProgressDisplay, ProgressEvent
from domain.shield.analyzers import get_analyzer
from domain.shield.artifacts.pdf_contract import compact_pdf_artifact_transport
from domain.shield.config import (
    get_shield_bundle,
    require_scan_profile_served,
    served_entities,
)
from domain.shield.core.concurrency import (
    AnalysisCapacityExhaustedError,
    analysis_slot,
    merge_concurrency_metadata,
)
from domain.shield.processing.analysis import (
    TextUnit,
    TextUnitProgressUpdate,
    analyze_text_units,
    anonymize_text_for_profile,
    build_matches,
)
from domain.shield.sources.image_ocr_source import analyze_image_ocr_with_shield
from domain.shield.sources.source_classifier import classify_file_bytes

from .errors import ShieldRequestError
from .schemas import (
    AnalysisSourceOutput,
    AnalyzePayload,
    ImageRedactionBox,
    OcrInput,
    PromptAnalysisRequest,
    ReadableUploadedFile,
    ScanProfile,
    UnifiedAnalysisResponse,
)
from .settings import (
    AI_PROCESSING_PROGRESS_END as _AI_PROCESSING_PROGRESS_END,
)
from .settings import (
    AI_PROCESSING_PROGRESS_START as _AI_PROCESSING_PROGRESS_START,
)
from .settings import (
    FILE_ANALYSIS_ACTIVITY_INTERVAL_SECONDS as _FILE_ANALYSIS_ACTIVITY_INTERVAL_SECONDS,
)
from .settings import (
    FILE_ANALYSIS_ACTIVITY_PROGRESS_RATIO as _FILE_ANALYSIS_ACTIVITY_PROGRESS_RATIO,
)
from .settings import (
    FILE_EXTRACTION_LABELS as _FILE_EXTRACTION_LABELS,
)
from .settings import (
    FILE_OUTPUT_LABELS as _FILE_OUTPUT_LABELS,
)
from .settings import (
    TEXT_UNIT_PROGRESS_MIN_INTERVAL_SECONDS as _TEXT_UNIT_PROGRESS_MIN_INTERVAL_SECONDS,
)
from .settings import (
    UNIT_SOURCE_DISPLAY_NAMES as _UNIT_SOURCE_DISPLAY_NAMES,
)


def _emit_progress(
    emit_progress: Callable[[ProgressEvent], None] | None,
    *,
    step: str,
    current: int,
    message: str,
    metadata: dict[str, Any] | None = None,
    display_label: str | None = None,
    display_detail: str | None = None,
) -> None:
    if emit_progress is None:
        return
    safe_progress = max(0, min(100, int(current)))
    detail = (
        display_detail.strip()
        if isinstance(display_detail, str) and display_detail.strip()
        else None
    )
    emit_progress(
        ProgressEvent(
            step=step,
            current=safe_progress,
            total=100,
            message=message,
            display=ProgressDisplay(
                progress=safe_progress,
                label=display_label or message,
                detail=detail,
            ),
            metadata=metadata,
        )
    )


def _safe_source_position(*, source_index: int, total_sources: int) -> tuple[int, int]:
    safe_total_sources = max(total_sources, 1)
    safe_source_index = min(max(source_index + 1, 1), safe_total_sources)
    return safe_source_index, safe_total_sources


def _source_progress_at_ratio(
    *,
    source_index: int,
    total_sources: int,
    ratio: float,
) -> int:
    start, end = _source_progress_window(source_index=source_index, total_sources=total_sources)
    range_width = max(1, end - start)
    safe_ratio = max(0.0, min(float(ratio), 1.0))
    current = start + int(safe_ratio * range_width)
    if safe_ratio >= 1.0:
        current = end
    return max(start, min(current, _AI_PROCESSING_PROGRESS_END))


def _unit_source_display_names(unit_source_type: str | None) -> tuple[str, str]:
    normalized = str(unit_source_type or "").strip()
    if not normalized:
        return ("section", "sections")
    if normalized in _UNIT_SOURCE_DISPLAY_NAMES:
        return _UNIT_SOURCE_DISPLAY_NAMES[normalized]
    label = normalized.replace("_", " ")
    return (label, f"{label}s")


def _unit_source_display_name(unit_source_type: str | None) -> str:
    return _unit_source_display_names(unit_source_type)[0]


def _long_file_analysis_label(file_kind: str) -> str:
    if file_kind == "pdf":
        return "Finalizing PDF"
    return "Processing file"


def _unit_count_phrase(processed: int, total: int, unit_source_type: str | None) -> str:
    singular, plural = _unit_source_display_names(unit_source_type)
    noun = singular if total == 1 else plural
    return f"{processed} of {total} {noun}"


def _pluralize(count: int, singular: str, plural: str) -> str:
    return f"{count} {singular if count == 1 else plural}"


def _file_extraction_label(file_kind: str) -> str:
    return _FILE_EXTRACTION_LABELS.get(file_kind, "Reading source content")


def _file_output_label(file_kind: str) -> str:
    return _FILE_OUTPUT_LABELS.get(file_kind, "Creating sanitized output")


def _json_object_or_none(value: object) -> JsonObject | None:
    if not isinstance(value, dict):
        return None
    return {str(key): _json_value(item) for key, item in value.items()}


def _json_value(value: object) -> JsonValue:
    if isinstance(value, str | int | float | bool) or value is None:
        return value
    if isinstance(value, list):
        return [_json_value(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _json_value(item) for key, item in value.items()}
    return str(value)


def _scan_profile_stats(profile: ScanProfile) -> dict[str, Any]:
    return {
        "entities_count": len(profile.entities),
        "banned_words_count": len(profile.banned_words),
        "regex_patterns_count": len(profile.regex_patterns),
        "redact_entities_count": len(profile.redact_entities),
        "uses_entity_scanner": bool(profile.entities),
        "uses_substring_scanner": bool(profile.banned_words),
        "uses_regex_scanner": bool(profile.regex_patterns),
    }


def _emit_source_phase_progress(
    emit_progress: Callable[[ProgressEvent], None] | None,
    *,
    step: str,
    phase: str,
    source_index: int,
    total_sources: int,
    source_id: str,
    source_type: str,
    progress_ratio: float,
    message: str,
    display_label: str,
    display_detail: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> None:
    if emit_progress is None:
        return

    safe_source_index, safe_total_sources = _safe_source_position(
        source_index=source_index,
        total_sources=total_sources,
    )
    payload: dict[str, Any] = {
        "phase": phase,
        "source_id": source_id,
        "source_type": source_type,
        "source_index": safe_source_index,
        "sources_total": safe_total_sources,
    }
    if metadata:
        payload.update(metadata)

    _emit_progress(
        emit_progress,
        step=step,
        current=_source_progress_at_ratio(
            source_index=source_index,
            total_sources=total_sources,
            ratio=progress_ratio,
        ),
        message=message,
        display_label=display_label,
        display_detail=display_detail,
        metadata=payload,
    )


def _analyze_prompt_source(
    prompt: str,
    profile: ScanProfile,
    *,
    text_unit_progress_callback: Callable[[TextUnitProgressUpdate], None] | None = None,
) -> AnalysisSourceOutput:
    prompt_unit = TextUnit(
        text=prompt,
        source_type="prompt",
        source_id="prompt",
    )
    analysis_result = analyze_text_units(
        text_units=[prompt_unit],
        profile=profile,
        progress_callback=text_unit_progress_callback,
    )

    unit_analysis = analysis_result.unit_analyses[0] if analysis_result.unit_analyses else None
    if not unit_analysis:
        return AnalysisSourceOutput(
            source_id="prompt",
            source_type="prompt",
            scan_detections=[],
            overall_risk_score=0.0,
            sanitized_prompt=prompt,
        )

    if unit_analysis.sanitized_text is not None:
        sanitized_prompt = unit_analysis.sanitized_text
    else:
        sanitized_prompt = anonymize_text_for_profile(
            prompt,
            unit_analysis.scan_result.scan_detections,
            profile,
        )

    matches = build_matches(
        analysis_result.scan_detections,
        source_text=prompt,
        source_id="prompt",
    )
    return AnalysisSourceOutput(
        source_id="prompt",
        source_type="prompt",
        scan_detections=analysis_result.scan_detections,
        matches=matches,
        overall_risk_score=analysis_result.overall_risk_score,
        sanitized_prompt=sanitized_prompt,
    )


def _analyze_image_source(
    ocr_input: OcrInput,
    profile: ScanProfile,
    *,
    text_unit_progress_callback: Callable[[TextUnitProgressUpdate], None] | None = None,
) -> AnalysisSourceOutput:
    analysis = analyze_image_ocr_with_shield(
        profile=profile,
        ocr_result=ocr_input.ocr_result,
        source_id=ocr_input.source_id,
        text_unit_progress_callback=text_unit_progress_callback,
    )

    matches = build_matches(
        analysis.scan_detections,
        source_text=analysis.source_text,
        source_id=ocr_input.source_id,
    )
    return AnalysisSourceOutput(
        source_id=ocr_input.source_id,
        source_type="image_ocr",
        scan_detections=analysis.scan_detections,
        matches=matches,
        overall_risk_score=analysis.overall_risk_score,
        redaction_boxes=[ImageRedactionBox.model_validate(box.__dict__) for box in analysis.redaction_boxes],
        ocr_text=analysis.ocr_text,
    )


async def _analyze_file_source(
    file: ReadableUploadedFile,
    profile: ScanProfile,
    source_id: str,
    text_unit_progress_callback: Callable[[TextUnitProgressUpdate], None] | None = None,
    emit_progress: Callable[[ProgressEvent], None] | None = None,
    source_index: int = 0,
    total_sources: int = 1,
) -> AnalysisSourceOutput:
    file_name = file.filename or source_id
    max_upload_bytes = get_shield_bundle().resource_limits.max_upload_bytes
    declared_size = getattr(file, "size", None)
    if isinstance(declared_size, int) and declared_size > max_upload_bytes:
        raise ShieldRequestError(
            f"Uploaded file '{file_name}' exceeds the {max_upload_bytes}-byte limit",
            code="file_too_large",
            status_code=413,
        )
    file_bytes = await file.read(max_upload_bytes + 1)
    if len(file_bytes) > max_upload_bytes:
        raise ShieldRequestError(
            f"Uploaded file '{file_name}' exceeds the {max_upload_bytes}-byte limit",
            code="file_too_large",
            status_code=413,
        )
    if not file_bytes:
        raise ShieldRequestError(
            f"Uploaded file '{file_name}' is empty",
            code="empty_file",
            status_code=400,
        )
    source_started_at = time.monotonic()

    _emit_source_phase_progress(
        emit_progress,
        step="prepare_source",
        phase="read_classify",
        source_index=source_index,
        total_sources=total_sources,
        source_id=source_id,
        source_type="file",
        progress_ratio=0.03,
        message=f"Reading and classifying file '{file_name}'...",
        display_label="Reading file",
        display_detail=f"Source {source_index + 1} of {max(total_sources, 1)}",
        metadata={
            "file_name": file_name,
            "file_size_bytes": len(file_bytes),
        },
    )

    try:
        classification = classify_file_bytes(
            file_name=file_name,
            file_bytes=file_bytes,
        )
    except ValueError as exc:
        raise ShieldRequestError(
            str(exc),
            code="file_type_unprocessable",
            status_code=422,
        ) from exc

    _emit_source_phase_progress(
        emit_progress,
        step="extract_source_text",
        phase="extract_text",
        source_index=source_index,
        total_sources=total_sources,
        source_id=source_id,
        source_type=classification.file_kind,
        progress_ratio=0.15,
        message=(
            f"{_file_extraction_label(classification.file_kind)} "
            f"for '{file_name}' ({classification.mime_type})."
        ),
        display_label=_file_extraction_label(classification.file_kind),
        display_detail=f"Detected type: {classification.file_kind}",
        metadata={
            "file_name": file_name,
            "file_kind": classification.file_kind,
            "mime_type": classification.mime_type,
            "file_size_bytes": len(file_bytes),
        },
    )

    analyzer = get_analyzer(classification.file_kind)
    if analyzer is None:
        raise ShieldRequestError(
            (
                "No analyzer registered for file kind "
                f"'{classification.file_kind}'. Register a plugin before serving requests."
            ),
            code="file_analyzer_unavailable",
            status_code=500,
        )

    _emit_source_phase_progress(
        emit_progress,
        step="scan_source_profile",
        phase="scan_source",
        source_index=source_index,
        total_sources=total_sources,
        source_id=source_id,
        source_type=classification.file_kind,
        progress_ratio=0.22,
        message=f"Preparing scan profile for '{file_name}'.",
        display_label="Preparing checks",
        display_detail=f"Source {source_index + 1} of {max(total_sources, 1)}",
        metadata={
            "file_name": file_name,
            "file_kind": classification.file_kind,
            "mime_type": classification.mime_type,
            **_scan_profile_stats(profile),
        },
    )

    analyze_signature: inspect.Signature | None = None
    try:
        analyze_signature = inspect.signature(analyzer.analyze)
    except (TypeError, ValueError):
        analyze_signature = None

    analysis_started_at = time.monotonic()
    accepts_text_unit_progress = (
        text_unit_progress_callback is not None
        and analyze_signature is not None
        and "text_unit_progress_callback" in analyze_signature.parameters
    )

    def run_analyzer() -> Any:
        kwargs: dict[str, Any] = {
            "file_bytes": file_bytes,
            "profile": profile,
            "source_id": source_id,
        }
        if accepts_text_unit_progress:
            kwargs["text_unit_progress_callback"] = text_unit_progress_callback
        return analyzer.analyze(**kwargs)

    analysis_task = asyncio.create_task(asyncio.to_thread(run_analyzer))
    activity_sequence = 0
    while True:
        try:
            analysis_result = await asyncio.wait_for(
                asyncio.shield(analysis_task),
                timeout=_FILE_ANALYSIS_ACTIVITY_INTERVAL_SECONDS,
            )
            break
        except TimeoutError:
            activity_sequence += 1
            _emit_source_phase_progress(
                emit_progress,
                step="finalize_source",
                phase="long_running_analysis",
                source_index=source_index,
                total_sources=total_sources,
                source_id=source_id,
                source_type=classification.file_kind,
                progress_ratio=_FILE_ANALYSIS_ACTIVITY_PROGRESS_RATIO,
                message=f"Still processing '{file_name}'.",
                display_label=_long_file_analysis_label(classification.file_kind),
                display_detail=f"Source {source_index + 1} of {max(total_sources, 1)}",
                metadata={
                    "file_name": file_name,
                    "file_kind": classification.file_kind,
                    "mime_type": classification.mime_type,
                    "analysis_elapsed_ms": int((time.monotonic() - analysis_started_at) * 1000),
                    "activity_sequence": activity_sequence,
                },
            )
    analysis_elapsed_ms = int((time.monotonic() - analysis_started_at) * 1000)
    scan_detections = list(getattr(analysis_result, "scan_detections", []) or [])
    overall_risk_score = float(getattr(analysis_result, "overall_risk_score", 0.0) or 0.0)

    _emit_source_phase_progress(
        emit_progress,
        step="postprocess_source",
        phase="postprocess_source",
        source_index=source_index,
        total_sources=total_sources,
        source_id=source_id,
        source_type=classification.file_kind,
        progress_ratio=0.94,
        message=f"Sanitizing content for '{file_name}'.",
        display_label="Sanitizing content",
        display_detail=f"Source {source_index + 1} of {max(total_sources, 1)}",
        metadata={
            "file_name": file_name,
            "file_kind": classification.file_kind,
            "mime_type": classification.mime_type,
            "analysis_elapsed_ms": analysis_elapsed_ms,
            "detections_count": len(scan_detections),
            "risk_score": overall_risk_score,
        },
    )

    payload_started_at = time.monotonic()
    raw_payload = analyzer.to_output_payload(
        source_id=source_id,
        analysis_result=analysis_result,
        profile=profile,
    )
    output_payload = AnalysisSourceOutput.model_validate(raw_payload)
    payload_elapsed_ms = int((time.monotonic() - payload_started_at) * 1000)
    encoded_payload_fields = [
        f"artifact:{artifact.role.value}:{artifact.kind.value}"
        for artifact in output_payload.artifacts
    ]

    _emit_source_phase_progress(
        emit_progress,
        step="encode_source_output",
        phase="encode_output",
        source_index=source_index,
        total_sources=total_sources,
        source_id=source_id,
        source_type=classification.file_kind,
        progress_ratio=0.98,
        message=f"Packaging results for '{file_name}'.",
        display_label="Packaging results",
        display_detail=f"Source {source_index + 1} of {max(total_sources, 1)}",
        metadata={
            "file_name": file_name,
            "file_kind": classification.file_kind,
            "mime_type": classification.mime_type,
            "payload_encode_elapsed_ms": payload_elapsed_ms,
            "encoded_payload_fields": encoded_payload_fields,
        },
    )

    _emit_source_phase_progress(
        emit_progress,
        step="generate_source_output",
        phase="generate_output",
        source_index=source_index,
        total_sources=total_sources,
        source_id=source_id,
        source_type=classification.file_kind,
        progress_ratio=1.0,
        message=f"{_file_output_label(classification.file_kind)} for '{file_name}'.",
        display_label=_file_output_label(classification.file_kind),
        display_detail=f"Source {source_index + 1} of {max(total_sources, 1)}",
        metadata={
            "file_name": file_name,
            "file_kind": classification.file_kind,
            "mime_type": classification.mime_type,
            "detections_count": len(output_payload.scan_detections),
            "analysis_elapsed_ms": analysis_elapsed_ms,
            "payload_encode_elapsed_ms": payload_elapsed_ms,
            "source_elapsed_ms": int((time.monotonic() - source_started_at) * 1000),
        },
    )

    return output_payload


def _source_progress_window(
    *,
    source_index: int,
    total_sources: int,
) -> tuple[int, int]:
    safe_total_sources = max(total_sources, 1)
    span = max(1, _AI_PROCESSING_PROGRESS_END - _AI_PROCESSING_PROGRESS_START)
    start = _AI_PROCESSING_PROGRESS_START + int((source_index / safe_total_sources) * span)
    end = _AI_PROCESSING_PROGRESS_START + int(((source_index + 1) / safe_total_sources) * span)
    if end <= start:
        end = min(_AI_PROCESSING_PROGRESS_END, start + 1)
    return start, min(end, _AI_PROCESSING_PROGRESS_END)


def _build_source_text_unit_progress_callback(
    emit_progress: Callable[[ProgressEvent], None] | None,
    *,
    source_index: int,
    total_sources: int,
    source_id: str,
    source_type: str,
    scan_progress_start_ratio: float = 0.24,
    scan_progress_end_ratio: float = 0.86,
) -> Callable[[TextUnitProgressUpdate], None] | None:
    if emit_progress is None:
        return None

    safe_scan_start_ratio = max(0.0, min(float(scan_progress_start_ratio), 1.0))
    safe_scan_end_ratio = max(
        safe_scan_start_ratio,
        min(float(scan_progress_end_ratio), 1.0),
    )
    last_emit_at: float | None = None
    last_progress = _source_progress_at_ratio(
        source_index=source_index,
        total_sources=total_sources,
        ratio=safe_scan_start_ratio,
    ) - 1

    def callback(update: TextUnitProgressUpdate) -> None:
        nonlocal last_emit_at, last_progress
        safe_total_units = max(update.total_units, 1)
        safe_processed_units = max(0, min(update.processed_units, safe_total_units))
        safe_source_index, safe_total_sources = _safe_source_position(
            source_index=source_index,
            total_sources=total_sources,
        )

        unit_ratio = safe_processed_units / safe_total_units
        progress_ratio = safe_scan_start_ratio + (
            unit_ratio * (safe_scan_end_ratio - safe_scan_start_ratio)
        )
        if safe_processed_units >= safe_total_units:
            progress_ratio = safe_scan_end_ratio
        current = _source_progress_at_ratio(
            source_index=source_index,
            total_sources=total_sources,
            ratio=progress_ratio,
        )

        now = time.monotonic()
        force_emit = safe_processed_units <= 1 or safe_processed_units >= safe_total_units
        if not force_emit:
            if current <= last_progress:
                return
            if last_emit_at is not None and (now - last_emit_at) < _TEXT_UNIT_PROGRESS_MIN_INTERVAL_SECONDS:
                return

        last_emit_at = now
        last_progress = current
        unit_display_name = _unit_source_display_name(update.source_type)
        unit_count_phrase = _unit_count_phrase(
            safe_processed_units, safe_total_units, update.source_type
        )
        if safe_total_sources > 1:
            source_progress_detail = (
                f"Source {safe_source_index} of {safe_total_sources} - {unit_count_phrase}"
            )
        else:
            source_progress_detail = unit_count_phrase
        _emit_progress(
            emit_progress,
            step="ai_processing",
            current=current,
            message=f"Scanning content ({source_progress_detail})",
            display_label="Scanning content",
            display_detail=source_progress_detail,
            metadata={
                "phase": "scan_units",
                "scan_scope": "text_content",
                "source_id": source_id,
                "source_type": source_type,
                "source_index": safe_source_index,
                "sources_total": safe_total_sources,
                "unit_source_id": update.source_id,
                "unit_source_type": update.source_type,
                "unit_source_label": unit_display_name,
                "processed_units": safe_processed_units,
                "total_units": safe_total_units,
                "detections_count": update.detections_count,
                "risk_score": update.risk_score,
                "skipped": update.skipped,
            },
        )

    return callback


def _aggregate_outputs(outputs: list[AnalysisSourceOutput]) -> UnifiedAnalysisResponse:
    scan_detections: list[Any] = []
    matches: list[Any] = []
    overall_risk_score = 0.0
    sanitized_prompt: str | None = None
    redaction_boxes: list[ImageRedactionBox] = []
    ocr_text: str | None = None
    metadata_by_source: JsonObject = {}

    for output in outputs:
        scan_detections.extend(output.scan_detections)
        matches.extend(output.matches)
        overall_risk_score = max(overall_risk_score, output.overall_risk_score)

        if sanitized_prompt is None and output.sanitized_prompt:
            sanitized_prompt = output.sanitized_prompt
        if output.redaction_boxes:
            redaction_boxes.extend(output.redaction_boxes)
        if ocr_text is None and output.ocr_text:
            ocr_text = output.ocr_text
        if output.metadata:
            metadata_by_source[output.source_id] = output.metadata

    metadata: JsonObject = {"sources": metadata_by_source} if metadata_by_source else {}
    stamped = compact_pdf_artifact_transport(
        {
            "outputs": [output.model_dump(mode="json") for output in outputs],
            "metadata": metadata,
        }
    )
    compacted_metadata = _json_object_or_none(stamped.get("metadata")) or metadata

    return UnifiedAnalysisResponse(
        scan_detections=scan_detections,
        matches=matches,
        overall_risk_score=overall_risk_score,
        outputs=outputs,
        sanitized_prompt=sanitized_prompt,
        redaction_boxes=redaction_boxes,
        ocr_text=ocr_text,
        metadata=compacted_metadata,
    )


async def analyze_files_payload(
    *,
    payload: AnalyzePayload,
    emit_progress: Callable[[ProgressEvent], None] | None = None,
) -> UnifiedAnalysisResponse:
    require_scan_profile_served(
        payload.scan_profile,
        served=served_entities(get_shield_bundle()),
    )
    try:
        with analysis_slot():
            response_payload = await _analyze_files_payload_inner(
                payload=payload,
                emit_progress=emit_progress,
            )
    except AnalysisCapacityExhaustedError as exc:
        raise ShieldRequestError(
            str(exc),
            code="analysis_capacity_exhausted",
            status_code=503,
        ) from exc
    _emit_progress(
        emit_progress,
        step="finalize",
        current=100,
        message="Shield analysis complete.",
        display_label="Analysis complete",
        metadata={
            "phase": "complete",
            "detections_count": len(response_payload.scan_detections),
            "outputs_count": len(response_payload.outputs),
        },
    )
    return response_payload


async def _analyze_files_payload_inner(
    *,
    payload: AnalyzePayload,
    emit_progress: Callable[[ProgressEvent], None] | None = None,
) -> UnifiedAnalysisResponse:
    outputs: list[AnalysisSourceOutput] = []
    total_sources = len(payload.ocr_inputs) + len(payload.files)
    start_time = time.time()

    _emit_progress(
        emit_progress,
        step="prepare_analysis",
        current=10,
        message="Preparing shield analysis inputs...",
        display_label="Preparing analysis",
        display_detail=(
            f"{_pluralize(total_sources, 'source', 'sources')}, "
            f"{_pluralize(len(payload.scan_profile.entities), 'entity', 'entities')}"
        ),
        metadata={
            "phase": "prepare",
            "entities": len(payload.scan_profile.entities),
            "ocr_inputs": len(payload.ocr_inputs),
            "files": len(payload.files),
            "sources_total": total_sources,
        },
    )

    processed = 0
    source_index = 0
    safe_total_sources = max(total_sources, 1)
    for ocr_input in payload.ocr_inputs:
        current_source_index = source_index
        _emit_source_phase_progress(
            emit_progress,
            step="prepare_source",
            phase="read_input",
            source_index=current_source_index,
            total_sources=total_sources,
            source_id=ocr_input.source_id,
            source_type="image_ocr",
            progress_ratio=0.03,
            message=f"Reading image text for source {processed + 1} of {safe_total_sources}.",
            display_label="Reading image text",
        )
        _emit_source_phase_progress(
            emit_progress,
            step="extract_source_text",
            phase="extract_text",
            source_index=current_source_index,
            total_sources=total_sources,
            source_id=ocr_input.source_id,
            source_type="image_ocr",
            progress_ratio=0.12,
            message="Preparing image text for scan.",
            display_label="Preparing image text",
        )
        source_progress_callback = _build_source_text_unit_progress_callback(
            emit_progress,
            source_index=current_source_index,
            total_sources=total_sources,
            source_id=ocr_input.source_id,
            source_type="image_ocr",
        )
        output = _analyze_image_source(
            ocr_input,
            payload.scan_profile,
            text_unit_progress_callback=source_progress_callback,
        )
        outputs.append(output)
        _emit_source_phase_progress(
            emit_progress,
            step="generate_source_output",
            phase="generate_output",
            source_index=current_source_index,
            total_sources=total_sources,
            source_id=ocr_input.source_id,
            source_type="image_ocr",
            progress_ratio=0.92,
            message="Preparing redacted image.",
            display_label="Preparing redacted image",
            metadata={
                "detections_count": len(output.scan_detections),
            },
        )
        processed += 1
        source_index += 1
        progress = _source_progress_at_ratio(
            source_index=current_source_index,
            total_sources=total_sources,
            ratio=1.0,
        )
        _emit_progress(
            emit_progress,
            step="ai_processing",
            current=progress,
            message=f"Source scan complete ({processed}/{safe_total_sources}).",
            display_label="Source scan complete",
            display_detail=f"Source {processed}/{safe_total_sources}",
            metadata={
                "phase": "scan_units_complete",
                "source_id": ocr_input.source_id,
                "source_type": "image_ocr",
                "source_index": processed,
                "sources_total": safe_total_sources,
                "processed_units": 1,
                "total_units": 1,
                "detections_count": len(output.scan_detections),
                "risk_score": output.overall_risk_score,
            },
        )

    for index, uploaded_file in enumerate(payload.files):
        source_id = uploaded_file.filename or f"file:{index}"
        current_source_index = source_index
        source_progress_callback = _build_source_text_unit_progress_callback(
            emit_progress,
            source_index=current_source_index,
            total_sources=total_sources,
            source_id=source_id,
            source_type="file",
        )
        output = await _analyze_file_source(
            uploaded_file,
            payload.scan_profile,
            source_id=source_id,
            text_unit_progress_callback=source_progress_callback,
            emit_progress=emit_progress,
            source_index=current_source_index,
            total_sources=total_sources,
        )
        outputs.append(output)
        processed += 1
        source_index += 1
        progress = _source_progress_at_ratio(
            source_index=current_source_index,
            total_sources=total_sources,
            ratio=1.0,
        )
        _emit_progress(
            emit_progress,
            step="ai_processing",
            current=progress,
            message=f"Source scan complete ({processed}/{safe_total_sources}).",
            display_label="Source scan complete",
            display_detail=f"Source {processed}/{safe_total_sources}",
            metadata={
                "phase": "scan_units_complete",
                "source_id": source_id,
                "source_type": output.source_type or "file",
                "source_index": processed,
                "sources_total": safe_total_sources,
                "processed_units": 1,
                "total_units": 1,
                "detections_count": len(output.scan_detections),
                "risk_score": output.overall_risk_score,
            },
        )

    if not outputs:
        raise ShieldRequestError(
            "No analyzable file inputs provided",
            code="no_analyzable_inputs",
            status_code=400,
        )

    response_payload = _aggregate_outputs(outputs)
    response_payload = response_payload.model_copy(
        update={"metadata": merge_concurrency_metadata(dict(response_payload.metadata or {}))},
    )
    scan_time = (time.time() - start_time) * 1000

    _emit_progress(
        emit_progress,
        step="finalize",
        current=98,
        message="Finalizing shield analysis response...",
        display_label="Finalizing analysis",
        metadata={
            "phase": "finalize",
            "scan_time_ms": int(scan_time),
            "detections_count": len(response_payload.scan_detections),
            "outputs_count": len(response_payload.outputs),
        },
    )

    return response_payload


def analyze_prompt_request(
    prompt_request: PromptAnalysisRequest,
    *,
    emit_progress: Callable[[ProgressEvent], None] | None = None,
) -> UnifiedAnalysisResponse:
    """Analyze a prompt against a ScanProfile (unified response shape)."""

    require_scan_profile_served(
        prompt_request.scan_profile,
        served=served_entities(get_shield_bundle()),
    )

    prompt_started_at = time.monotonic()
    _emit_progress(
        emit_progress,
        step="prepare_analysis",
        current=10,
        message="Preparing prompt analysis...",
        display_label="Preparing prompt analysis",
        display_detail=_pluralize(len(prompt_request.scan_profile.entities), "entity", "entities"),
        metadata={
            "phase": "prepare",
            "entities": len(prompt_request.scan_profile.entities),
            "prompt_chars": len(prompt_request.prompt),
            "source_id": "prompt",
            "source_type": "prompt",
            "source_index": 1,
            "sources_total": 1,
        },
    )

    def on_text_unit_progress(update: TextUnitProgressUpdate) -> None:
        safe_total_units = max(update.total_units, 1)
        safe_processed_units = max(0, min(update.processed_units, safe_total_units))
        unit_display_name = _unit_source_display_name(update.source_type)
        unit_count_phrase = _unit_count_phrase(
            safe_processed_units, safe_total_units, update.source_type
        )
        current = 20 + int((safe_processed_units / safe_total_units) * 70)
        if safe_processed_units >= safe_total_units:
            current = 90
        _emit_progress(
            emit_progress,
            step="ai_processing",
            current=min(current, 90),
            message=f"Scanning prompt ({unit_count_phrase}).",
            display_label="Scanning prompt",
            display_detail=unit_count_phrase,
            metadata={
                "phase": "scan_units",
                "source_id": update.source_id,
                "source_type": update.source_type,
                "source_index": 1,
                "sources_total": 1,
                "unit_source_id": update.source_id,
                "unit_source_type": update.source_type,
                "unit_source_label": unit_display_name,
                "processed_units": safe_processed_units,
                "total_units": safe_total_units,
                "detections_count": update.detections_count,
                "risk_score": update.risk_score,
                "skipped": update.skipped,
            },
        )

    try:
        with analysis_slot():
            output = _analyze_prompt_source(
                prompt_request.prompt,
                prompt_request.scan_profile,
                text_unit_progress_callback=on_text_unit_progress if emit_progress else None,
            )
    except AnalysisCapacityExhaustedError as exc:
        raise ShieldRequestError(
            str(exc),
            code="analysis_capacity_exhausted",
            status_code=503,
        ) from exc

    processing_time_ms = int((time.monotonic() - prompt_started_at) * 1000)
    _emit_progress(
        emit_progress,
        step="postprocess_analysis",
        current=96,
        message="Applying anonymization and final checks.",
        display_label="Finalizing prompt",
        metadata={
            "phase": "postprocess",
            "source_id": "prompt",
            "source_type": "prompt",
            "source_index": 1,
            "sources_total": 1,
            "processing_time_ms": processing_time_ms,
            "detections_count": len(output.scan_detections),
            "sanitized_changed": output.sanitized_prompt != prompt_request.prompt,
        },
    )
    _emit_progress(
        emit_progress,
        step="finalize",
        current=100,
        message="Prompt analysis complete.",
        display_label="Analysis complete",
        metadata={
            "phase": "complete",
            "source_id": "prompt",
            "source_type": "prompt",
            "source_index": 1,
            "sources_total": 1,
            "processing_time_ms": processing_time_ms,
            "detections_count": len(output.scan_detections),
        },
    )

    return UnifiedAnalysisResponse(
        sanitized_prompt=output.sanitized_prompt,
        scan_detections=output.scan_detections,
        matches=output.matches,
        overall_risk_score=output.overall_risk_score,
        outputs=[
            AnalysisSourceOutput(
                source_id="prompt",
                source_type="prompt",
                scan_detections=output.scan_detections,
                matches=output.matches,
                overall_risk_score=output.overall_risk_score,
                sanitized_prompt=output.sanitized_prompt,
            )
        ],
    )
