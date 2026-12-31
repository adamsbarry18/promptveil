from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from domain.shield.calibration.types import CalibrationArtifact
from domain.shield.core.models import ScanProfile
from domain.shield.core.utils import (
    CONFUSABLE_CHAR_REPLACEMENTS,
    has_alpha_neighbor,
    has_uppercase_neighbor,
    safe_float,
    safe_int,
)
from domain.shield.processing.analysis import (
    TextUnit,
    TextUnitProgressUpdate,
    analyze_text_units,
    filter_detections_for_redaction,
)
from domain.shield.scanners.base import ScanDetection

OCR_CONFUSABLE_REPLACEMENTS: dict[str, str] = {
    **CONFUSABLE_CHAR_REPLACEMENTS,
    "’": "'",
    "`": "'",
}
IBAN_PREFIX_PATTERN = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]{2}[0-9]{2}")
EMAIL_LIKE_ENTITIES = frozenset({"EMAIL_ADDRESS", "URL"})
EMAIL_FRAGMENT_CHARS = frozenset("@._-+/:%?#=&")
EMAIL_VALUE_PATTERN = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
EMAIL_LOCAL_PART_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._%+-]{1,63}$")
EMAIL_DOMAIN_PART_PATTERN = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z]{2,})+$")
EMAIL_LOCAL_PART_LABELS = frozenset({"contact", "email", "mail", "courriel", "adresse"})
EMAIL_LOCAL_PART_STOPWORDS = EMAIL_LOCAL_PART_LABELS | frozenset({"at", "for", "me", "to"})


@dataclass(frozen=True)
class OcrWordBox:
    """Single OCR word with its bounding box and text offsets."""

    index: int
    text: str
    left: int
    top: int
    width: int
    height: int
    conf: float | None
    start: int
    end: int


@dataclass(frozen=True)
class ImageRedactionBox:
    """Bounding box to redact/highlight in an image."""

    left: int
    top: int
    width: int
    height: int
    entity: str
    score: float
    text: str


@dataclass(frozen=True)
class ImageDataShieldAnalysisResult:
    """Shield analysis result for OCR-derived image data.

    Implements ``HasSourceText`` via the ``source_text`` property so callers
    can slice the original detected span out of the OCR text.
    """

    scan_detections: list[ScanDetection]
    overall_risk_score: float
    redaction_boxes: list[ImageRedactionBox]
    ocr_text: str
    diagnostics: dict[str, Any] | None = None

    @property
    def source_text(self) -> str | None:
        return self.ocr_text or None


def analyze_image_ocr_with_shield(
    *,
    profile: ScanProfile,
    ocr_result: dict[str, list[Any]],
    source_id: str = "image",
    threshold_overrides: Mapping[str, float] | None = None,
    calibration: CalibrationArtifact | None = None,
    text_unit_progress_callback: Callable[[TextUnitProgressUpdate], None] | None = None,
    unit_parallelism_enabled: bool = True,
    chunk_parallelism_enabled: bool = True,
) -> ImageDataShieldAnalysisResult:
    """
    Analyze OCR output using a ScanProfile.

    Presidio's image redactor OCR format uses parallel arrays under keys such as
    text/left/top/width/height/conf. We follow that same shape here.
    """
    ocr_text, word_boxes = build_word_boxes_from_ocr_result(ocr_result)

    text_unit = TextUnit(
        text=ocr_text,
        source_type="image_ocr",
        source_id=source_id,
        metadata={"word_count": len(word_boxes)},
    )
    analysis = analyze_text_units(
        text_units=[text_unit],
        profile=profile,
        threshold_overrides=threshold_overrides,
        calibration=calibration,
        progress_callback=text_unit_progress_callback,
        unit_parallelism_enabled=unit_parallelism_enabled,
        chunk_parallelism_enabled=chunk_parallelism_enabled,
    )
    unit_analysis = analysis.unit_analyses[0] if analysis.unit_analyses else None
    if not unit_analysis:
        return ImageDataShieldAnalysisResult(
            scan_detections=[],
            overall_risk_score=0.0,
            redaction_boxes=[],
            ocr_text=ocr_text,
            diagnostics=None,
        )

    normalized_detections = _rewrite_contact_like_url_detections(
        ocr_text=ocr_text,
        word_boxes=word_boxes,
        detections=analysis.scan_detections,
        source_id=source_id,
    )
    redaction_boxes = _build_redaction_boxes(
        word_boxes,
        filter_detections_for_redaction(normalized_detections, profile),
    )
    return ImageDataShieldAnalysisResult(
        scan_detections=normalized_detections,
        overall_risk_score=max(
            analysis.overall_risk_score,
            max((float(detection.score or 0.0) for detection in normalized_detections), default=0.0),
        ),
        redaction_boxes=redaction_boxes,
        ocr_text=ocr_text,
        diagnostics=getattr(unit_analysis.scan_result, "diagnostics", None) if unit_analysis else None,
    )


def build_word_boxes_from_ocr_result(ocr_result: dict[str, list[Any]]) -> tuple[str, list[OcrWordBox]]:
    """Convert OCR dict arrays into normalized word boxes and concatenated text."""
    required_keys = ["text", "left", "top", "width", "height"]
    missing = [key for key in required_keys if key not in ocr_result]
    if missing:
        raise ValueError(f"OCR result missing required keys: {', '.join(missing)}")

    texts = ocr_result["text"]
    lefts = ocr_result["left"]
    tops = ocr_result["top"]
    widths = ocr_result["width"]
    heights = ocr_result["height"]
    confs = ocr_result.get("conf", [])

    lengths = [len(texts), len(lefts), len(tops), len(widths), len(heights)]
    if len(set(lengths)) != 1:
        raise ValueError("OCR result arrays must have the same length")

    word_count = len(texts)
    block_nums = ocr_result.get("block_num")
    par_nums = ocr_result.get("par_num")
    line_nums = ocr_result.get("line_num")
    has_line_info = (
        isinstance(block_nums, list)
        and isinstance(par_nums, list)
        and isinstance(line_nums, list)
        and len(block_nums) == word_count
        and len(par_nums) == word_count
        and len(line_nums) == word_count
    )

    boxes: list[OcrWordBox] = []
    text_parts: list[str] = []
    cursor = 0
    prev_line_key: tuple[int, int, int] | None = None

    for index, raw_text in enumerate(texts):
        text = _normalize_ocr_token(str(raw_text or ""))
        if not text.strip():
            continue

        line_key: tuple[int, int, int] | None = None
        if has_line_info:
            assert block_nums is not None and par_nums is not None and line_nums is not None
            line_key = (
                safe_int(block_nums[index]),
                safe_int(par_nums[index]),
                safe_int(line_nums[index]),
            )

        if text_parts:
            new_line = (
                line_key is not None
                and prev_line_key is not None
                and line_key != prev_line_key
            )
            separator = "\n" if new_line else " "
            text_parts.append(separator)
            cursor += 1
        prev_line_key = line_key

        start = cursor
        end = start + len(text)
        cursor = end
        text_parts.append(text)

        conf = safe_float(confs[index]) if index < len(confs) else None
        boxes.append(
            OcrWordBox(
                index=index,
                text=text,
                left=safe_int(lefts[index]),
                top=safe_int(tops[index]),
                width=safe_int(widths[index]),
                height=safe_int(heights[index]),
                conf=conf,
                start=start,
                end=end,
            )
        )

    return "".join(text_parts), boxes


def _normalize_ocr_token(token: str) -> str:
    chars = list(token)
    protected_positions = {
        index
        for match in IBAN_PREFIX_PATTERN.finditer(token)
        for index in range(match.start(), match.end())
    }
    normalized: list[str] = []
    for index, char in enumerate(chars):
        if index in protected_positions:
            normalized.append(char)
            continue

        replacement = OCR_CONFUSABLE_REPLACEMENTS.get(char)
        if replacement is None:
            normalized.append(char)
            continue

        if char in {"’", "`"}:
            normalized.append(replacement)
            continue

        if not has_alpha_neighbor(chars, index):
            normalized.append(char)
            continue

        if replacement.isalpha() and has_uppercase_neighbor(chars, index):
            normalized.append(replacement.upper())
        else:
            normalized.append(replacement)

    return "".join(normalized)


def _build_redaction_boxes(
    word_boxes: list[OcrWordBox],
    detections: list[ScanDetection],
) -> list[ImageRedactionBox]:
    boxes: list[ImageRedactionBox] = []
    seen: set[tuple[int, int, int, int, str]] = set()

    for detection in detections:
        is_contact_like = _is_contact_like_detection(detection)
        matched_indices = [
            index
            for index, word in enumerate(word_boxes)
            if not (word.end <= detection.start or word.start >= detection.end)
        ]
        if not matched_indices:
            continue

        if is_contact_like:
            if not (detection.metadata or {}).get("ocr_email_split_tokens"):
                matched_indices = _expand_contact_like_match(
                    word_boxes,
                    matched_indices,
                    detection=detection,
                )
            merged_box = _build_merged_redaction_box(
                word_boxes=word_boxes,
                matched_indices=matched_indices,
                detection=detection,
            )
            if merged_box is not None:
                merged_key = (
                    merged_box.left,
                    merged_box.top,
                    merged_box.width,
                    merged_box.height,
                    merged_box.entity,
                )
                if merged_key not in seen:
                    seen.add(merged_key)
                    boxes.append(merged_box)
            continue

        for index in matched_indices:
            word = word_boxes[index]
            key = (word.left, word.top, word.width, word.height, detection.entity)
            if key in seen:
                continue
            seen.add(key)

            boxes.append(
                ImageRedactionBox(
                    left=word.left,
                    top=word.top,
                    width=word.width,
                    height=word.height,
                    entity=detection.entity,
                    score=detection.score,
                    text=word.text,
                )
            )

    return boxes


def _rewrite_contact_like_url_detections(
    *,
    ocr_text: str,
    word_boxes: list[OcrWordBox],
    detections: list[ScanDetection],
    source_id: str,
) -> list[ScanDetection]:
    _ = ocr_text
    rewritten: list[ScanDetection] = []
    seen: set[tuple[int, int, str]] = set()
    email_indexes_by_value: dict[str, int] = {}

    for detection in detections:
        candidate = _reconstruct_email_like_url_detection(word_boxes=word_boxes, detection=detection)
        normalized = candidate or detection
        metadata = normalized.metadata or {}
        candidate_email_value = (
            str(metadata.get("ocr_email_value")).casefold().strip()
            if metadata.get("ocr_email_value")
            else ""
        )
        if candidate_email_value:
            existing_index = email_indexes_by_value.get(candidate_email_value)
            if existing_index is not None:
                existing = rewritten[existing_index]
                existing_span = max(0, int(existing.end) - int(existing.start))
                candidate_span = max(0, int(normalized.end) - int(normalized.start))
                if candidate_span and (existing_span == 0 or candidate_span < existing_span):
                    old_key = (int(existing.start), int(existing.end), str(existing.entity))
                    seen.discard(old_key)
                    rewritten[existing_index] = normalized
                    seen.add((int(normalized.start), int(normalized.end), str(normalized.entity)))
                continue

        key = (int(normalized.start), int(normalized.end), str(normalized.entity))
        if key in seen:
            continue
        seen.add(key)
        if candidate_email_value:
            email_indexes_by_value[candidate_email_value] = len(rewritten)
        rewritten.append(normalized)

    for split_detection in _detect_split_email_tokens(word_boxes=word_boxes, source_id=source_id):
        key = (int(split_detection.start), int(split_detection.end), str(split_detection.entity))
        if key in seen:
            continue
        overlapping_indexes = [
            index
            for index, existing in enumerate(rewritten)
            if _detections_overlap(split_detection, existing)
        ]
        if any(rewritten[index].entity == "EMAIL_ADDRESS" for index in overlapping_indexes):
            continue
        for index in reversed(overlapping_indexes):
            existing = rewritten[index]
            if existing.entity != "URL":
                continue
            old_key = (int(existing.start), int(existing.end), str(existing.entity))
            seen.discard(old_key)
            del rewritten[index]
        seen.add(key)
        rewritten.append(split_detection)

    return rewritten


def _detect_split_email_tokens(
    *,
    word_boxes: list[OcrWordBox],
    source_id: str,
) -> list[ScanDetection]:
    """Recover OCR emails split as adjacent local-part and domain tokens."""
    detections: list[ScanDetection] = []
    for index, local_word in enumerate(word_boxes[:-1]):
        domain_word = word_boxes[index + 1]
        local = local_word.text.strip(" \t\r\n<>[]{}()\"'`.,;:!?")
        domain = domain_word.text.strip(" \t\r\n<>[]{}()\"'`.,;:!?")
        if not _looks_split_email_pair(local_word, domain_word, local=local, domain=domain):
            continue

        normalized_email = f"{local}@{domain}"
        metadata = {
            "source_type": "image_ocr",
            "source_id": source_id,
            "ocr_email_reconstructed": True,
            "ocr_email_split_tokens": True,
            "ocr_email_value": normalized_email,
            "text": normalized_email,
        }
        detections.append(
            ScanDetection(
                start=local_word.start,
                end=domain_word.end,
                entity="EMAIL_ADDRESS",
                score=1.0,
                explanation="OCR split email reconstructed from adjacent tokens",
                metadata=metadata,
            )
        )
    return detections


def _looks_split_email_pair(
    local_word: OcrWordBox,
    domain_word: OcrWordBox,
    *,
    local: str,
    domain: str,
) -> bool:
    if not local or not domain:
        return False
    if "@" in local or "@" in domain:
        return False
    if local.casefold() in EMAIL_LOCAL_PART_STOPWORDS:
        return False
    if not EMAIL_LOCAL_PART_PATTERN.fullmatch(local):
        return False
    if not EMAIL_DOMAIN_PART_PATTERN.fullmatch(domain):
        return False
    if not _is_same_line(local_word, domain_word):
        return False

    local_right = local_word.left + max(local_word.width, 0)
    gap = domain_word.left - local_right
    if gap < 0:
        return True
    max_gap = max(10, int(max(local_word.height, domain_word.height) * 0.9))
    return gap <= max_gap


def _detections_overlap(lhs: ScanDetection, rhs: ScanDetection) -> bool:
    return int(lhs.start) < int(rhs.end) and int(rhs.start) < int(lhs.end)


def _reconstruct_email_like_url_detection(
    *,
    word_boxes: list[OcrWordBox],
    detection: ScanDetection,
) -> ScanDetection | None:
    if detection.entity != "URL":
        return None

    matched_indices = [
        index
        for index, word in enumerate(word_boxes)
        if not (word.end <= detection.start or word.start >= detection.end)
    ]
    if not matched_indices:
        return None

    expanded_indices = _expand_contact_like_match(
        word_boxes=word_boxes,
        matched_indices=matched_indices,
        detection=detection,
    )
    if not expanded_indices:
        return None

    candidate_text = " ".join(word_boxes[index].text for index in expanded_indices if word_boxes[index].text)
    normalized_email = _normalize_email_candidate(candidate_text)
    if not normalized_email:
        return None

    first_index = expanded_indices[0]
    last_index = expanded_indices[-1]
    metadata = dict(detection.metadata or {})
    metadata["ocr_email_reconstructed"] = True
    metadata["ocr_email_value"] = normalized_email
    metadata["text"] = normalized_email
    metadata["derived_from_entity"] = detection.entity

    return ScanDetection(
        start=word_boxes[first_index].start,
        end=word_boxes[last_index].end,
        entity="EMAIL_ADDRESS",
        score=float(detection.score or 0.0),
        explanation=detection.explanation,
        metadata=metadata,
    )


def _normalize_email_candidate(candidate_text: str) -> str | None:
    candidate = candidate_text.strip()
    if not candidate or "@" not in candidate:
        return None

    local, domain = candidate.split("@", 1)
    local = local.strip(" \t\r\n<>[]{}()\"'`.,;:!?")
    domain = re.sub(r"\s+", "", domain).strip(" \t\r\n<>[]{}()\"'`.,;:!?")
    if not local or not domain:
        return None

    local_tokens = [token for token in re.split(r"\s+", local) if token]
    if len(local_tokens) >= 2:
        leading_label = re.sub(r"[^a-z]", "", local_tokens[0].casefold())
        if leading_label in EMAIL_LOCAL_PART_LABELS:
            local_tokens = local_tokens[1:]
    local = "".join(local_tokens).strip(" \t\r\n<>[]{}()\"'`.,;:!?")
    if not local:
        return None

    normalized = f"{local}@{domain}"
    if not EMAIL_VALUE_PATTERN.fullmatch(normalized):
        return None
    return normalized


def _build_merged_redaction_box(
    *,
    word_boxes: list[OcrWordBox],
    matched_indices: list[int],
    detection: ScanDetection,
) -> ImageRedactionBox | None:
    if not matched_indices:
        return None

    matched_words = [word_boxes[index] for index in matched_indices]
    left = min(word.left for word in matched_words)
    top = min(word.top for word in matched_words)
    right = max(word.left + max(word.width, 0) for word in matched_words)
    bottom = max(word.top + max(word.height, 0) for word in matched_words)
    if right <= left or bottom <= top:
        return None

    return ImageRedactionBox(
        left=left,
        top=top,
        width=right - left,
        height=bottom - top,
        entity=detection.entity,
        score=detection.score,
        text=" ".join(word.text for word in matched_words if word.text),
    )


def _is_contact_like_detection(detection: ScanDetection) -> bool:
    if detection.entity in EMAIL_LIKE_ENTITIES:
        return True

    if detection.entity != "REGEX_MATCH":
        return False

    pattern = str((detection.metadata or {}).get("pattern") or "")
    return "@" in pattern


def _expand_contact_like_match(
    word_boxes: list[OcrWordBox],
    matched_indices: list[int],
    *,
    detection: ScanDetection,
) -> list[int]:
    if not matched_indices:
        return matched_indices

    expanded = set(matched_indices)
    left = min(matched_indices)
    right = max(matched_indices)
    allow_alnum_neighbors = _allow_alnum_neighbor_expansion(
        detection=detection,
        word_boxes=word_boxes,
        matched_indices=matched_indices,
    )
    alnum_left_budget = 2
    alnum_right_budget = 2

    cursor = left - 1
    while cursor >= 0:
        current = word_boxes[cursor]
        next_word = word_boxes[cursor + 1]
        if not _is_contact_like_neighbor(
            current,
            next_word,
            allow_alnum=allow_alnum_neighbors and alnum_left_budget > 0,
        ):
            break
        if not _looks_contact_fragment(current.text):
            alnum_left_budget -= 1
        expanded.add(cursor)
        cursor -= 1

    cursor = right + 1
    while cursor < len(word_boxes):
        previous = word_boxes[cursor - 1]
        current = word_boxes[cursor]
        if not _is_contact_like_neighbor(
            current,
            previous,
            allow_alnum=allow_alnum_neighbors and alnum_right_budget > 0,
        ):
            break
        if not _looks_contact_fragment(current.text):
            alnum_right_budget -= 1
        expanded.add(cursor)
        cursor += 1

    return sorted(expanded)


def _allow_alnum_neighbor_expansion(
    *,
    detection: ScanDetection,
    word_boxes: list[OcrWordBox],
    matched_indices: list[int],
) -> bool:
    if detection.entity == "EMAIL_ADDRESS":
        return True

    if detection.entity == "REGEX_MATCH":
        pattern = str((detection.metadata or {}).get("pattern") or "")
        if "@" in pattern:
            return True

    return any("@" in word_boxes[index].text for index in matched_indices)


def _is_contact_like_neighbor(candidate: OcrWordBox, anchor: OcrWordBox, *, allow_alnum: bool) -> bool:
    if not (
        _looks_contact_fragment(candidate.text)
        or (allow_alnum and _looks_alnum_fragment(candidate.text))
    ):
        return False

    if not _is_same_line(candidate, anchor):
        return False

    anchor_right = anchor.left + max(anchor.width, 0)
    gap = candidate.left - anchor_right
    if gap < 0:
        return True

    max_gap = max(8, int(max(candidate.height, anchor.height) * 0.8))
    return gap <= max_gap


def _looks_contact_fragment(token: str) -> bool:
    normalized = token.strip()
    if not normalized:
        return False
    if " " in normalized:
        return False
    if not any(char.isalnum() for char in normalized):
        return False
    return any(char in EMAIL_FRAGMENT_CHARS for char in normalized)


def _looks_alnum_fragment(token: str) -> bool:
    normalized = token.strip()
    return len(normalized) >= 3 and normalized.isalnum()


def _is_same_line(lhs: OcrWordBox, rhs: OcrWordBox) -> bool:
    tolerance = max(4, int(max(lhs.height, rhs.height) * 0.6))
    return abs(lhs.top - rhs.top) <= tolerance
