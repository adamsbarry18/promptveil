from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field

from core.cancellation import raise_if_cancelled
from core.json_types import JsonObject
from core.logger import get_logger
from domain.shield.calibration.types import CalibrationArtifact
from domain.shield.config import get_shield_bundle
from domain.shield.core.concurrency import cap_parallel_workers
from domain.shield.core.logging_context import suppress_scan_debug_logs
from domain.shield.core.models import ShieldMatch, ScanProfile
from domain.shield.core.utils import detect_language
from domain.shield.processing.anonymizers import default_anonymizer
from domain.shield.processing.chunking import (
    TextChunk,
    chunk_text,
    merge_chunk_scan_results,
)
from domain.shield.processing.json_preprocessing import (
    format_json_path,
    serialize_json_payload,
    set_json_string_value_at_path,
    try_extract_json_string_values,
)
from domain.shield.processing.scanner_pool import get_scanner_pool
from domain.shield.scanners.base import ScanDetection, ScanResult
from domain.shield.scanners.entity_calibration import (
    pop_calibration_artifact,
    push_calibration_artifact,
)
from domain.shield.scanners.multi_scanner import MultiScanner, ScannerLike

__all__ = [
    "TextUnit",
    "TextUnitAnalysis",
    "MultiTextUnitAnalysisResult",
    "TextUnitProgressUpdate",
    "analyze_text_units",
    "build_matches",
    "anonymize_text_for_profile",
    "filter_detections_for_redaction",
    "detection_requires_redaction",
    "build_multi_scanner_from_profile",
]

_RESERVED_SOURCE_METADATA_KEYS = frozenset({"source_type", "source_id", "source_metadata"})
_JSON_AWARE_SOURCE_TYPES = frozenset({"prompt", "text_file"})
_analysis_logger = get_logger("shield.analysis")

ProfileFingerprint = tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]
ThresholdOverrideFingerprint = tuple[tuple[str, float], ...]
ScannerCacheKey = tuple[str, str, ProfileFingerprint, ThresholdOverrideFingerprint]


@dataclass(frozen=True)
class TextUnit:
    """
    Normalized text unit for shield analysis.

    Any source adapter (PDF, images with OCR, XLSX, CSV, ...) should emit
    TextUnit objects. Large texts are automatically chunked during scanning.
    """

    text: str
    source_type: str
    source_id: str
    metadata: JsonObject = field(default_factory=dict)


@dataclass(frozen=True)
class TextUnitAnalysis:
    """Analysis result for one TextUnit."""

    text_unit: TextUnit
    detected_language: str
    scan_result: ScanResult
    sanitized_text: str | None = None


@dataclass(frozen=True)
class MultiTextUnitAnalysisResult:
    """Aggregated analysis across text units."""

    unit_analyses: list[TextUnitAnalysis]
    scan_detections: list[ScanDetection]
    overall_risk_score: float


@dataclass(frozen=True)
class TextUnitProgressUpdate:
    """Progress payload emitted after each scanned text unit."""

    processed_units: int
    total_units: int
    source_type: str
    source_id: str
    detections_count: int
    risk_score: float
    skipped: bool = False


def detection_requires_redaction(detection: ScanDetection, profile: ScanProfile) -> bool:
    """Check whether a detection falls under one of the profile's redaction lists."""
    if detection.entity in profile.redact_entities:
        return True
    metadata = detection.metadata or {}
    banned_word = metadata.get("banned_word")
    if isinstance(banned_word, str) and banned_word in profile.redact_banned_words:
        return True
    pattern = metadata.get("pattern")
    if isinstance(pattern, str) and pattern in profile.redact_regex_patterns:
        return True
    return False


def filter_detections_for_redaction(
    detections: list[ScanDetection],
    profile: ScanProfile,
) -> list[ScanDetection]:
    """Keep only detections the profile asked to redact."""
    return [detection for detection in detections if detection_requires_redaction(detection, profile)]


def anonymize_text_for_profile(
    text: str,
    detections: list[ScanDetection],
    profile: ScanProfile,
) -> str:
    """Anonymize ``text`` using only the detections the profile asked to redact."""
    return default_anonymizer.anonymize(text, filter_detections_for_redaction(detections, profile))


def _detection_span_text(detection: ScanDetection) -> str | None:
    """Return span text previously attached to the detection, if any."""
    metadata = detection.metadata or {}
    meta_text = metadata.get("text")
    if isinstance(meta_text, str):
        cleaned = meta_text.strip()
        if cleaned:
            return cleaned
    return None


def _enrich_detection_span_text(
    detection: ScanDetection,
    *,
    source_text: str | None,
    source_text_by_id: Mapping[str, str] | None = None,
    fallback_source_id: str | None = None,
) -> ScanDetection:
    """Attach ``metadata["text"]`` when offsets map into an available source string.

    Centralizes span capture so every match-building path (prompt, PDF page, OCR,
    xlsx cell) persists the match value on the detection itself - not only the
    text-unit normalization path.
    """
    if _detection_span_text(detection) is not None:
        return detection

    detection_source_id = _detection_source_id(detection, fallback_source_id)
    resolved_source_text = source_text
    if detection_source_id and source_text_by_id:
        resolved_source_text = source_text_by_id.get(detection_source_id, resolved_source_text)

    metadata = detection.metadata or {}
    json_path = metadata.get("json_path")
    if isinstance(json_path, str) and json_path:
        # Offsets are relative to the JSON leaf value. Never fall through to
        # slicing the raw document - that would poison metadata["text"] with
        # unrelated characters and later hide the <ENTITY> placeholder.
        values_by_path = _json_values_by_path(resolved_source_text)
        json_value_text = values_by_path.get(json_path)
        if json_value_text is not None and 0 <= detection.start < detection.end <= len(json_value_text):
            next_metadata = dict(metadata)
            next_metadata["text"] = json_value_text[detection.start : detection.end]
            return detection.model_copy(update={"metadata": next_metadata})
        return detection

    if resolved_source_text is not None and 0 <= detection.start < detection.end <= len(resolved_source_text):
        next_metadata = dict(metadata)
        next_metadata["text"] = resolved_source_text[detection.start : detection.end]
        return detection.model_copy(update={"metadata": next_metadata})

    return detection


def _slice_span(source_text: str | None, detection: ScanDetection) -> tuple[str, int | None, int | None]:
    """Return ``(text, start, end)`` for one detection.

    Prefer slicing from ``source_text``. If offsets cannot be applied, fall back
    to ``detection.metadata["text"]`` captured at scan time so clients never
    need the original prompt to recover the match value. Only as a last resort
    emit a ``<ENTITY>`` placeholder.
    """
    if source_text is not None and 0 <= detection.start < detection.end <= len(source_text):
        return source_text[detection.start : detection.end], detection.start, detection.end

    meta_text = _detection_span_text(detection)
    if meta_text is not None:
        start = detection.start if detection.start >= 0 else None
        end = detection.end if detection.end > detection.start else None
        if start is not None and end is not None and end <= detection.start:
            start, end = None, None
        return meta_text, start, end

    return f"<{detection.entity}>", None, None


def _detection_source_id(detection: ScanDetection, fallback: str | None) -> str | None:
    metadata = detection.metadata or {}
    source_id = metadata.get("source_id")
    return str(source_id) if source_id else fallback


def _json_values_by_path(source_text: str | None) -> dict[str, str]:
    if source_text is None:
        return {}

    extraction = try_extract_json_string_values(source_text)
    if extraction is None:
        return {}

    return {format_json_path(leaf.path): leaf.value for leaf in extraction.leaves}


def _slice_detection_span(
    *,
    detection: ScanDetection,
    source_text: str | None,
    source_text_by_id: Mapping[str, str] | None,
    fallback_source_id: str | None,
    json_value_cache: dict[str, dict[str, str]],
) -> tuple[str, int | None, int | None]:
    metadata = detection.metadata or {}
    detection_source_id = _detection_source_id(detection, fallback_source_id)
    resolved_source_text = source_text
    if detection_source_id and source_text_by_id:
        resolved_source_text = source_text_by_id.get(detection_source_id, resolved_source_text)

    json_path = metadata.get("json_path")
    if isinstance(json_path, str) and json_path:
        # Same contract as enrichment: offsets belong to the leaf value only.
        cache_key = detection_source_id or "__default__"
        values_by_path = json_value_cache.get(cache_key)
        if values_by_path is None:
            values_by_path = _json_values_by_path(resolved_source_text)
            json_value_cache[cache_key] = values_by_path
        json_value_text = values_by_path.get(json_path)
        return _slice_span(json_value_text, detection)

    return _slice_span(resolved_source_text, detection)


def build_matches(
    detections: list[ScanDetection],
    *,
    source_text: str | None = None,
    source_text_by_id: Mapping[str, str] | None = None,
    source_id: str | None = None,
) -> list[ShieldMatch]:
    """Build the client-facing ``ShieldMatch`` list from every detection.

    Each detection produces exactly one match. Spans are resolved from
    ``source_text`` / ``source_text_by_id`` when offsets apply, otherwise from
    the span text captured on the detection at scan time. Output is sorted
    deterministically by ``(start or -1, entity_type, text)``.
    """
    enriched_detections = [
        _enrich_detection_span_text(
            detection,
            source_text=source_text,
            source_text_by_id=source_text_by_id,
            fallback_source_id=source_id,
        )
        for detection in detections
    ]

    matches: list[ShieldMatch] = []
    json_value_cache: dict[str, dict[str, str]] = {}
    for detection in enriched_detections:
        detection_source_id = _detection_source_id(detection, source_id)
        span_text, start, end = _slice_detection_span(
            detection=detection,
            source_text=source_text,
            source_text_by_id=source_text_by_id,
            fallback_source_id=source_id,
            json_value_cache=json_value_cache,
        )
        metadata = detection.metadata or {}
        matches.append(
            ShieldMatch(
                entity_type=detection.entity,
                text=span_text,
                score=detection.score,
                start=start,
                end=end,
                source_id=detection_source_id,
                recognizer=str(metadata.get("recognizer_name") or "") or None,
                language=str(metadata.get("analyzer_language") or "") or None,
                detection_pass=str(metadata.get("detection_pass") or "") or None,
            )
        )

    matches.sort(key=lambda m: (m.start if m.start is not None else -1, m.entity_type, m.text))
    return matches


def build_multi_scanner_from_profile(
    profile: ScanProfile,
    language: str,
    *,
    source_type: str = "prompt",
    threshold_overrides: Mapping[str, float] | None = None,
) -> MultiScanner:
    """
    Build MultiScanner from a scan profile.

    Uses ScannerPool for lazy loading and caching heavy dependencies (NER models).
    """
    all_entities = sorted({str(entity).strip() for entity in profile.entities if str(entity or "").strip()})
    all_banned_words = sorted({word for word in profile.banned_words if word})
    all_regex_patterns = sorted({pattern for pattern in profile.regex_patterns if pattern})

    # Cutoffs come from calibration.thresholds. entity_thresholds on the
    # scanner carry only explicit per-scan overrides (eval candidates).
    entity_thresholds: dict[str, float] = {}
    if threshold_overrides:
        for entity in all_entities:
            if entity in threshold_overrides:
                entity_thresholds[entity] = float(threshold_overrides[entity])

    scanner_pool = get_scanner_pool()
    scanners: list[ScannerLike] = []

    if all_entities:
        entity_scanner = scanner_pool.get_entity_scanner(
            entities=list(all_entities),
            language=language,
            entity_thresholds=entity_thresholds,
            source_type=source_type,
        )
        scanners.append(entity_scanner)

    if all_banned_words:
        substring_scanner = scanner_pool.get_substring_scanner(banned_words=all_banned_words)
        scanners.append(substring_scanner)

    if all_regex_patterns:
        regex_scanner = scanner_pool.get_regex_scanner(patterns=all_regex_patterns)
        scanners.append(regex_scanner)

    return MultiScanner(scanners=scanners)


def _profile_fingerprint(profile: ScanProfile) -> ProfileFingerprint:
    """Fingerprint the scan-affecting profile fields for scanner cache keys.

    Redaction lists are deliberately excluded: they never change which scanners
    are built, only how their detections are consumed afterwards.
    """
    return (
        tuple(sorted(set(profile.entities))),
        tuple(sorted(set(profile.banned_words))),
        tuple(sorted(set(profile.regex_patterns))),
    )


def _scanner_cache_key(
    profile: ScanProfile,
    detected_language: str,
    source_type: str,
    threshold_overrides: Mapping[str, float] | None,
) -> ScannerCacheKey:
    """Cache scanners by language, source type, and effective scan configuration."""
    override_fingerprint: ThresholdOverrideFingerprint = tuple(
        sorted((str(entity), float(threshold)) for entity, threshold in (threshold_overrides or {}).items())
    )
    return (detected_language, source_type, _profile_fingerprint(profile), override_fingerprint)


def _profile_scans_anything(profile: ScanProfile) -> bool:
    return bool(profile.entities or profile.banned_words or profile.regex_patterns)


def _normalize_detection_for_text_unit(
    detection: ScanDetection,
    text_unit: TextUnit,
    *,
    detected_language: str,
) -> ScanDetection:
    """
    Attach source metadata to a detection while preserving canonical provenance keys.

    Canonical keys (`source_type`, `source_id`) are always derived from TextUnit fields.
    """
    metadata = dict(detection.metadata or {})
    source_metadata = {
        key: value
        for key, value in text_unit.metadata.items()
        if key not in _RESERVED_SOURCE_METADATA_KEYS
    }

    if source_metadata:
        metadata.update(source_metadata)
        metadata["source_metadata"] = source_metadata

    metadata["source_type"] = text_unit.source_type
    metadata["source_id"] = text_unit.source_id
    metadata["detected_language"] = detected_language
    # Persist the resolved span so ShieldMatch.text stays usable even when
    # build_matches is called without the original source_text.
    if "text" not in metadata and 0 <= detection.start < detection.end <= len(text_unit.text):
        metadata["text"] = text_unit.text[detection.start : detection.end]

    normalized_detection = detection.model_copy(deep=True)
    normalized_detection.metadata = metadata
    return normalized_detection


def _scan_chunk(scanner: ScannerLike, chunk_text_str: str) -> ScanResult:
    """Scan a single chunk in a worker thread with debug logs suppressed."""
    raise_if_cancelled()
    with suppress_scan_debug_logs():
        return scanner.scan(chunk_text_str)


def _scan_text_with_chunking(
    text: str,
    scanner: ScannerLike,
    *,
    parallel_enabled: bool = True,
) -> ScanResult:
    """
    Scan text, automatically chunking if it exceeds the default chunk size.

    Unique chunks are scanned in parallel only when enough unique chunks are
    present to amortize thread-pool overhead. Duplicate chunks reuse results
    from the first scan (deduplication before dispatch).
    Language detection happens on the full text before chunking.
    """
    chunks = chunk_text(text)
    if len(chunks) == 1 and chunks[0].offset == 0:
        return scanner.scan(text)

    unique_texts = list(dict.fromkeys(chunk.text for chunk in chunks))
    cache_hits = len(chunks) - len(unique_texts)
    parallelism = get_shield_bundle().parallelism
    parallel_unique_chunk_threshold = max(2, parallelism.chunk_scan_parallel_min_unique_chunks)
    workers_used = 1

    if len(unique_texts) == 1:
        try:
            result = _scan_chunk(scanner, unique_texts[0])
        except Exception:
            _analysis_logger.exception(
                "analysis.chunk_scan_failed: unique_text_len=%s text_len=%s",
                len(unique_texts[0]),
                len(text),
            )
            raise
        chunk_scan_cache = {unique_texts[0]: result}
    elif not parallel_enabled or len(unique_texts) < parallel_unique_chunk_threshold:
        chunk_scan_cache = {}
        for chunk_text_str in unique_texts:
            try:
                chunk_scan_cache[chunk_text_str] = _scan_chunk(scanner, chunk_text_str)
            except Exception:
                _analysis_logger.exception(
                    "analysis.chunk_scan_failed: chunk_len=%s text_len=%s",
                    len(chunk_text_str),
                    len(text),
                )
                raise
    else:
        workers_requested = min(parallelism.chunk_scan_workers, len(unique_texts))
        workers_used, release_cpu_workers = cap_parallel_workers(workers_requested)
        chunk_scan_cache = {}
        try:
            with ThreadPoolExecutor(max_workers=workers_used, thread_name_prefix="chunk_scan") as executor:
                future_to_text = {
                    executor.submit(_scan_chunk, scanner, chunk_text_str): chunk_text_str
                    for chunk_text_str in unique_texts
                }
                for future in as_completed(future_to_text):
                    chunk_text_str = future_to_text[future]
                    try:
                        chunk_scan_cache[chunk_text_str] = future.result()
                    except Exception:
                        _analysis_logger.exception(
                            "analysis.chunk_scan_failed: chunk_len=%s text_len=%s",
                            len(chunk_text_str),
                            len(text),
                        )
                        raise
        finally:
            release_cpu_workers()

    chunk_results: list[tuple[TextChunk, ScanResult]] = [
        (chunk, chunk_scan_cache[chunk.text]) for chunk in chunks
    ]

    merged = merge_chunk_scan_results(chunk_results)
    entity_counts = Counter(str(detection.entity) for detection in merged.scan_detections)
    execution_mode = "parallel" if workers_used > 1 else "sequential"
    _analysis_logger.info(
        (
            "analysis.chunk_scan_recap: text_len=%s chunks=%s unique_chunks=%s cache_hits=%s "
            "workers=%s mode=%s parallel_threshold=%s detections=%s entities=%s risk_score=%.3f"
        ),
        len(text),
        len(chunks),
        len(unique_texts),
        cache_hits,
        workers_used,
        execution_mode,
        parallel_unique_chunk_threshold,
        len(merged.scan_detections),
        dict(sorted(entity_counts.items())),
        merged.risk_score,
    )
    return merged


def _scan_text_with_optional_json_value_extraction(
    *,
    text: str,
    scanner: ScannerLike,
    profile: ScanProfile,
    chunk_parallelism_enabled: bool = True,
) -> tuple[ScanResult, str | None]:
    extraction = try_extract_json_string_values(text)
    if extraction is None:
        return _scan_text_with_chunking(
            text,
            scanner,
            parallel_enabled=chunk_parallelism_enabled,
        ), None

    scan_detections: list[ScanDetection] = []
    max_risk_score = 0.0
    payload = extraction.payload
    payload_modified = False

    for leaf in extraction.leaves:
        raise_if_cancelled()
        leaf_result = _scan_text_with_chunking(
            leaf.value,
            scanner,
            parallel_enabled=chunk_parallelism_enabled,
        )
        if not leaf_result.scan_detections:
            continue

        max_risk_score = max(max_risk_score, leaf_result.risk_score)
        redacting_detections = filter_detections_for_redaction(
            leaf_result.scan_detections,
            profile,
        )
        if redacting_detections:
            sanitized_value = default_anonymizer.anonymize(
                leaf.value,
                redacting_detections,
            )
            if sanitized_value != leaf.value:
                payload = set_json_string_value_at_path(payload, leaf.path, sanitized_value)
                payload_modified = True

        json_path = format_json_path(leaf.path)
        for detection in leaf_result.scan_detections:
            normalized_detection = detection.model_copy(deep=True)
            detection_metadata = dict(normalized_detection.metadata or {})
            detection_metadata["json_path"] = json_path
            detection_metadata["json_value_local_start"] = int(normalized_detection.start)
            detection_metadata["json_value_local_end"] = int(normalized_detection.end)
            normalized_detection.metadata = detection_metadata
            scan_detections.append(normalized_detection)

    if not scan_detections:
        return (
            ScanResult(
                scan_detections=[],
                is_valid=True,
                risk_score=0.0,
            ),
            None,
        )

    scan_detections.sort(
        key=lambda detection: (
            str((detection.metadata or {}).get("json_path") or ""),
            detection.start,
            detection.end,
            detection.entity,
        )
    )
    return (
        ScanResult(
            scan_detections=scan_detections,
            is_valid=False,
            risk_score=max_risk_score,
        ),
        serialize_json_payload(payload) if payload_modified else text,
    )


def _emit_text_unit_progress(
    progress_callback: Callable[[TextUnitProgressUpdate], None] | None,
    update: TextUnitProgressUpdate,
) -> None:
    if progress_callback is None:
        return
    try:
        progress_callback(update)
    except Exception:
        _analysis_logger.debug(
            "analysis.progress_callback_failed: source_type=%s source_id=%s",
            update.source_type,
            update.source_id,
            exc_info=True,
        )


@dataclass
class _PreparedUnit:
    """A text unit with precomputed language, profile, and scanner - ready for scanning."""

    index: int
    unit: TextUnit
    detected_language: str
    profile: ScanProfile
    scanner: MultiScanner


def _scan_single_unit(
    prepared: _PreparedUnit,
    *,
    chunk_parallelism_enabled: bool = True,
) -> tuple[int, ScanResult, str | None]:
    """Scan one prepared unit. Returns (index, scan_result, sanitized_text)."""
    raise_if_cancelled()
    if prepared.unit.source_type in _JSON_AWARE_SOURCE_TYPES:
        scan_result, sanitized_text = _scan_text_with_optional_json_value_extraction(
            text=prepared.unit.text,
            scanner=prepared.scanner,
            profile=prepared.profile,
            chunk_parallelism_enabled=chunk_parallelism_enabled,
        )
    else:
        scan_result = _scan_text_with_chunking(
            prepared.unit.text,
            prepared.scanner,
            parallel_enabled=chunk_parallelism_enabled,
        )
        sanitized_text = None
    return prepared.index, scan_result, sanitized_text


def _prepared_scan_key(prepared: _PreparedUnit) -> tuple[int, str]:
    """Key used to deduplicate expensive scans across identical units."""
    return (id(prepared.scanner), prepared.unit.text)


def analyze_text_units(
    *,
    text_units: list[TextUnit],
    profile: ScanProfile,
    threshold_overrides: Mapping[str, float] | None = None,
    calibration: CalibrationArtifact | None = None,
    progress_callback: Callable[[TextUnitProgressUpdate], None] | None = None,
    unit_parallelism_enabled: bool = True,
    chunk_parallelism_enabled: bool = True,
) -> MultiTextUnitAnalysisResult:
    """
    Analyze text units against a single scan profile and aggregate detections.

    Phase 1 (sequential): detect language, build scanners.
    Phase 2 (conditional parallel): scan units, using a thread pool only above
      a configurable threshold, while emitting progress as each unit completes.
    Phase 3 (sequential): aggregate results in original order.

    When ``calibration`` is set (eval candidate), scanners use that artifact's
    calibrators + thresholds; ``threshold_overrides`` are ignored to avoid mixing
    raw-scale cutoffs with calibrated scores.
    """
    effective_overrides = None if calibration is not None else threshold_overrides
    override_token = (
        push_calibration_artifact(calibration) if calibration is not None else None
    )
    try:
        return _analyze_text_units_inner(
            text_units=text_units,
            profile=profile,
            threshold_overrides=effective_overrides,
            progress_callback=progress_callback,
            unit_parallelism_enabled=unit_parallelism_enabled,
            chunk_parallelism_enabled=chunk_parallelism_enabled,
        )
    finally:
        if override_token is not None:
            pop_calibration_artifact(override_token)


def _analyze_text_units_inner(
    *,
    text_units: list[TextUnit],
    profile: ScanProfile,
    threshold_overrides: Mapping[str, float] | None,
    progress_callback: Callable[[TextUnitProgressUpdate], None] | None,
    unit_parallelism_enabled: bool,
    chunk_parallelism_enabled: bool,
) -> MultiTextUnitAnalysisResult:
    scanner_cache: dict[ScannerCacheKey, MultiScanner] = {}
    total_units = sum(1 for unit in text_units if unit.text.strip())
    language_cache: dict[str, str] = {}
    profile_scans_anything = _profile_scans_anything(profile)

    # -- Phase 1: prepare (language detection + scanner resolution) ----------
    prepared_units: list[_PreparedUnit] = []
    skipped_indices: list[int] = []

    for idx, unit in enumerate(text_units):
        if not unit.text.strip():
            continue

        if not profile_scans_anything:
            skipped_indices.append(idx)
            continue

        language_sample = unit.text[
            : get_shield_bundle().chunking.language_detection_sample_size
        ]
        detected_language = language_cache.get(language_sample)
        if detected_language is None:
            detected_language = detect_language(language_sample)
            language_cache[language_sample] = detected_language

        cache_key = _scanner_cache_key(
            profile,
            detected_language,
            unit.source_type,
            threshold_overrides,
        )
        scanner = scanner_cache.get(cache_key)
        if scanner is None:
            scanner = build_multi_scanner_from_profile(
                profile,
                detected_language,
                source_type=unit.source_type,
                threshold_overrides=threshold_overrides,
            )
            scanner_cache[cache_key] = scanner

        prepared_units.append(
            _PreparedUnit(
                index=idx,
                unit=unit,
                detected_language=detected_language,
                profile=profile,
                scanner=scanner,
            )
        )

    # -- Phase 2: scan and emit progress as units complete --------------------
    scan_results: dict[int, tuple[ScanResult, str | None]] = {}
    processed_units = 0

    for idx in sorted(skipped_indices):
        unit = text_units[idx]
        processed_units += 1
        _emit_text_unit_progress(
            progress_callback,
            TextUnitProgressUpdate(
                processed_units=processed_units,
                total_units=total_units,
                source_type=unit.source_type,
                source_id=unit.source_id,
                detections_count=0,
                risk_score=0.0,
                skipped=True,
            ),
        )

    parallelism = get_shield_bundle().parallelism
    parallel_unit_threshold = max(2, parallelism.unit_scan_parallel_min_prepared_units)
    scan_groups: dict[tuple[int, str], list[_PreparedUnit]] = {}
    for prepared in prepared_units:
        key = _prepared_scan_key(prepared)
        group = scan_groups.get(key)
        if group is None:
            scan_groups[key] = [prepared]
        else:
            group.append(prepared)
    unique_prepared_units = [group[0] for group in scan_groups.values()]

    def _register_group_scan_result(
        *,
        prepared: _PreparedUnit,
        scan_result: ScanResult,
        sanitized_text: str | None,
    ) -> None:
        nonlocal processed_units
        key = _prepared_scan_key(prepared)
        for grouped_prepared in scan_groups[key]:
            scan_results[grouped_prepared.index] = (scan_result, sanitized_text)
            processed_units += 1
            _emit_text_unit_progress(
                progress_callback,
                TextUnitProgressUpdate(
                    processed_units=processed_units,
                    total_units=total_units,
                    source_type=grouped_prepared.unit.source_type,
                    source_id=grouped_prepared.unit.source_id,
                    detections_count=len(scan_result.scan_detections),
                    risk_score=scan_result.risk_score,
                ),
            )

    if not unit_parallelism_enabled or len(unique_prepared_units) < parallel_unit_threshold:
        for prepared in unique_prepared_units:
            _, scan_result, sanitized_text = _scan_single_unit(
                prepared,
                chunk_parallelism_enabled=chunk_parallelism_enabled,
            )
            _register_group_scan_result(
                prepared=prepared,
                scan_result=scan_result,
                sanitized_text=sanitized_text,
            )
    else:
        workers_requested = min(parallelism.unit_scan_workers, len(unique_prepared_units))
        workers, release_cpu_workers = cap_parallel_workers(workers_requested)
        try:
            with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="unit_scan") as executor:
                futures = {
                    executor.submit(
                        _scan_single_unit,
                        prepared,
                        # The outer unit pool already owns the CPU slots. Nested
                        # chunk pools could otherwise deadlock while waiting for
                        # slots held by their own parent workers.
                        chunk_parallelism_enabled=False,
                    ): prepared
                    for prepared in unique_prepared_units
                }
                for future in as_completed(futures):
                    prepared = futures[future]
                    _, scan_result, sanitized_text = future.result()
                    _register_group_scan_result(
                        prepared=prepared,
                        scan_result=scan_result,
                        sanitized_text=sanitized_text,
                    )
        finally:
            release_cpu_workers()

    # -- Phase 3: aggregate in original order --------------------------------
    aggregated_detections: list[ScanDetection] = []
    unit_analyses: list[TextUnitAnalysis] = []
    overall_risk_score = 0.0

    for prepared in prepared_units:
        scan_result, sanitized_text = scan_results[prepared.index]
        overall_risk_score = max(overall_risk_score, scan_result.risk_score)
        unit_analyses.append(
            TextUnitAnalysis(
                text_unit=prepared.unit,
                detected_language=prepared.detected_language,
                scan_result=scan_result,
                sanitized_text=sanitized_text,
            )
        )
        for detection in scan_result.scan_detections:
            aggregated_detections.append(
                _normalize_detection_for_text_unit(
                    detection, prepared.unit, detected_language=prepared.detected_language,
                )
            )

    return MultiTextUnitAnalysisResult(
        unit_analyses=unit_analyses,
        scan_detections=aggregated_detections,
        overall_risk_score=overall_risk_score,
    )
