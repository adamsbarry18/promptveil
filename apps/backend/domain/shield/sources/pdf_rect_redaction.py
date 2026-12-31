"""MuPDF body-text extract and redact-by-rect.

The same rawdict char walk feeds scan text and leftover checks. Redact-by-rect
uses rawdict character bboxes (one rect per word run, 20% height inset each
side), punches intersecting image pixels, and blackouts the page when a leftover
fragment remains or apply fails.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Sequence
from typing import Any, Literal

import pymupdf

from core.cancellation import CancellationError, raise_if_cancelled

type Rect = tuple[float, float, float, float]
type RedactAction = Literal["redact", "blackout", "skip"]

BLACK_FILL = (0.0, 0.0, 0.0)
LINK_OVERLAP_PADDING_PT = 2.0
MIN_REDACT_HEIGHT_PT = 2.0
REDACT_HEIGHT_INSET = 0.2
# rawdict defaults to the page rect and drops off-page glyphs; scan needs those.
UNBOUNDED_CLIP = pymupdf.Rect(-1_000_000, -1_000_000, 1_000_000, 1_000_000)


REDACT_IMAGE_PIXELS = pymupdf.PDF_REDACT_IMAGE_PIXELS  # type: ignore[attr-defined]
REDACT_TEXT_REMOVE = pymupdf.PDF_REDACT_TEXT_REMOVE  # type: ignore[attr-defined]


def open_pdf_document(pdf_bytes: bytes) -> pymupdf.Document:
    """Open a PDF from bytes for body-text extract or redact-by-rect."""
    raise_if_cancelled()
    try:
        return pymupdf.open(stream=pdf_bytes, filetype="pdf")
    except CancellationError:
        raise
    except Exception as exc:
        raise ValueError("Unable to open PDF for body-text extract.") from exc


def close_pdf_document(document: pymupdf.Document | None) -> None:
    """Close a MuPDF document opened by ``open_pdf_document``."""
    if document is None:
        return
    try:
        document.close()
    except CancellationError:
        raise
    except Exception:
        return


def extract_pdf_body_texts(pdf_bytes: bytes) -> list[str]:
    """Extract per-page body text with the same MuPDF char walk used for leftover checks."""
    document = open_pdf_document(pdf_bytes)
    try:
        texts: list[str] = []
        for page_index in range(document.page_count):
            raise_if_cancelled()
            texts.append(extract_page_body_text(document[page_index]))
        return texts
    finally:
        close_pdf_document(document)


def extract_page_body_text(page: Any) -> str:
    """Return concatenated MuPDF body-text characters for scan or leftover checks."""
    return "".join(char for char, _bbox in extract_page_chars(page))


def extract_page_chars(page: Any) -> list[tuple[str, Rect]]:
    """Walk rawdict characters in reading order, with each character bbox."""
    raise_if_cancelled()
    try:
        raw = page.get_text("rawdict", clip=UNBOUNDED_CLIP)
    except CancellationError:
        raise
    except Exception as exc:
        raise ValueError("Unable to extract PDF body text.") from exc

    characters: list[tuple[str, Rect]] = []
    for block in raw.get("blocks", []):
        if int(block.get("type", 0) or 0) != 0:
            continue
        for line in block.get("lines", []):
            line_chars: list[tuple[str, Rect]] = []
            for span in line.get("spans", []):
                for item in span.get("chars", []):
                    char = str(item.get("c") or "")
                    bbox = item.get("bbox")
                    if not char or bbox is None or len(bbox) != 4:
                        continue
                    line_chars.append(
                        (char, (float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3])))
                    )
            if not line_chars:
                continue
            if characters and not characters[-1][0].isspace():
                characters.append(("\n", (0.0, 0.0, 0.0, 0.0)))
            characters.extend(line_chars)
    return characters


def page_has_leftover_fragment(*, page_text: str, fragments: Sequence[str]) -> bool:
    """Return True when an original detection fragment is still extractable."""
    if not page_text or not fragments:
        return False

    normalized_page = _normalized_leftover_text(page_text)
    for fragment in fragments:
        stripped = fragment.strip()
        if not stripped:
            continue
        if stripped in page_text:
            return True
        normalized_fragment = _normalized_leftover_text(stripped)
        if normalized_fragment and normalized_fragment in normalized_page:
            return True
    return False


def apply_page_redactions(page: Any) -> bool:
    """Apply pending redact-by-rect annots: remove overlapping glyphs and punch image pixels."""
    raise_if_cancelled()
    try:
        applied = page.apply_redactions(
            images=REDACT_IMAGE_PIXELS,
            text=REDACT_TEXT_REMOVE,
        )
    except CancellationError:
        raise
    except Exception:
        return False
    return applied is not False


def blackout_page(page: Any) -> bool:
    """Replace the page with a full-page black fill and drop its annotations."""
    raise_if_cancelled()
    try:
        drop_all_annotations(page)
        page.add_redact_annot(page.rect, text="", fill=BLACK_FILL, cross_out=False)
        applied = page.apply_redactions(
            images=REDACT_IMAGE_PIXELS,
            text=REDACT_TEXT_REMOVE,
        )
        if applied is False:
            return False
        drop_all_annotations(page)
    except CancellationError:
        raise
    except Exception:
        return False
    return True


def drop_all_annotations(page: Any) -> int:
    """Drop every annotation on a page that is being blacked out."""
    removed = 0
    for annot in _annotation_list(page):
        raise_if_cancelled()
        try:
            page.delete_annot(annot)
            removed += 1
        except CancellationError:
            raise
        except Exception:
            continue
    return removed


def drop_redacted_link_annots(
    page: Any,
    *,
    rects: Sequence[Rect],
    redacted_texts: Sequence[str],
    overlap_padding: float = LINK_OVERLAP_PADDING_PT,
) -> int:
    """Drop link annots that overlap a redact rect or mention a redacted needle."""
    needles = [text.strip().lower() for text in redacted_texts if text and text.strip()]
    removed = 0
    for annot in _annotation_list(page):
        raise_if_cancelled()
        if not _annot_is_link(annot):
            continue
        if _link_annot_is_redacted(
            annot,
            rects=rects,
            needles=needles,
            overlap_padding=overlap_padding,
        ):
            try:
                page.delete_annot(annot)
                removed += 1
            except CancellationError:
                raise
            except Exception:
                continue
    return removed


def redact_pdf_body_text(
    pdf_bytes: bytes,
    text_ranges_by_page: dict[int, list[tuple[int, int, str]]],
    *,
    page_text_by_index: dict[int, str] | None = None,
    max_pdf_pages: int | None = None,
) -> bytes:
    """Redact body-text detections with redact-by-rect on the current document.

    Matching scan text maps detection offsets to word-run rects; otherwise every
    exact fragment is redacted. A leftover fragment or apply failure blackouts
    the page. Pages with no extractable body text are skipped.
    """
    if not text_ranges_by_page:
        return pdf_bytes

    scanned_text_by_index = page_text_by_index or {}
    document = open_pdf_document(pdf_bytes)
    try:
        if max_pdf_pages is not None and document.page_count > max_pdf_pages:
            raise ValueError(
                f"PDF has too many pages ({document.page_count} > {max_pdf_pages})."
            )
        for page_index, page_ranges in text_ranges_by_page.items():
            raise_if_cancelled()
            if page_index < 0 or page_index >= document.page_count:
                continue
            merged = _merge_ranges(page_ranges)
            if not merged:
                continue
            _redact_document_page(
                page=document[page_index],
                page_number=page_index + 1,
                ranges=merged,
                scanned_text=scanned_text_by_index.get(page_index, ""),
            )
        try:
            return document.tobytes(garbage=4, deflate=True)
        except CancellationError:
            raise
        except Exception as exc:
            raise ValueError("Unable to write redacted PDF.") from exc
    finally:
        close_pdf_document(document)


def _redact_document_page(
    *,
    page: Any,
    page_number: int,
    ranges: list[tuple[int, int, str]],
    scanned_text: str,
) -> None:
    current_chars = extract_page_chars(page)
    current_text = "".join(char for char, _bbox in current_chars)
    fragments = _fragments_from_ranges(scanned_text, ranges)
    rects, action = resolve_redact_action(
        current_chars=current_chars,
        current_text=current_text,
        scanned_text=scanned_text,
        ranges=ranges,
    )
    if action == "skip":
        return
    if action == "blackout":
        _blackout_or_raise(page, page_number=page_number)
        return

    drop_redacted_link_annots(page, rects=rects, redacted_texts=fragments)
    if rects and not _add_redact_annots(page, rects):
        _blackout_or_raise(page, page_number=page_number)
        return
    if rects and not apply_page_redactions(page):
        _blackout_or_raise(page, page_number=page_number)
        return

    leftover_text = extract_page_body_text(page)
    if page_has_leftover_fragment(page_text=leftover_text, fragments=fragments):
        _blackout_or_raise(page, page_number=page_number)


def resolve_redact_action(
    *,
    current_chars: list[tuple[str, Rect]],
    current_text: str,
    scanned_text: str,
    ranges: list[tuple[int, int, str]],
) -> tuple[list[Rect], RedactAction]:
    """Map detection offsets or exact fragments to word-run rects on this page."""
    if not current_text.strip():
        return [], "skip"

    if not scanned_text:
        return [], "blackout"

    if current_text == scanned_text:
        return _rects_for_ranges(current_chars, ranges), "redact"

    rects: list[Rect] = []
    missing_fragment = False
    for start, end, _entity in ranges:
        if end <= start or start < 0 or end > len(scanned_text):
            missing_fragment = True
            continue
        fragment = scanned_text[start:end]
        if not fragment.strip():
            continue
        occurrences = _exact_occurrences(current_text, fragment)
        if not occurrences:
            missing_fragment = True
            continue
        rects.extend(
            _rects_for_ranges(
                current_chars,
                [(occ_start, occ_end, "") for occ_start, occ_end in occurrences],
            )
        )

    if missing_fragment:
        return [], "blackout"
    return rects, "redact"


def _add_redact_annots(page: Any, rects: Sequence[Rect]) -> bool:
    try:
        for rect in rects:
            raise_if_cancelled()
            page.add_redact_annot(pymupdf.Rect(rect), text="", fill=BLACK_FILL, cross_out=False)
    except CancellationError:
        raise
    except Exception:
        return False
    return True


def _blackout_or_raise(page: Any, *, page_number: int) -> None:
    if blackout_page(page):
        return
    raise ValueError(f"PDF page {page_number} could not be blacked out.")


def _rects_for_ranges(
    characters: list[tuple[str, Rect]],
    ranges: Sequence[tuple[int, int, str]],
) -> list[Rect]:
    rects: list[Rect] = []
    char_count = len(characters)
    for start, end, _entity in ranges:
        if end <= start or start < 0 or end > char_count:
            continue
        run: list[Rect] = []
        for index in range(start, end):
            char, bbox = characters[index]
            if char.isspace():
                union = _union_rects(run)
                if union is not None:
                    rects.append(_shrink_rect_height(union))
                run = []
                continue
            run.append(bbox)
        union = _union_rects(run)
        if union is not None:
            rects.append(_shrink_rect_height(union))
    return rects


def _union_rects(rects: Sequence[Rect]) -> Rect | None:
    if not rects:
        return None
    return (
        min(rect[0] for rect in rects),
        min(rect[1] for rect in rects),
        max(rect[2] for rect in rects),
        max(rect[3] for rect in rects),
    )


def _shrink_rect_height(rect: Rect) -> Rect:
    x0, y0, x1, y1 = rect
    height = y1 - y0
    if height <= MIN_REDACT_HEIGHT_PT:
        return rect
    inset = height * REDACT_HEIGHT_INSET
    if height - 2.0 * inset < MIN_REDACT_HEIGHT_PT:
        center_y = (y0 + y1) / 2.0
        half = MIN_REDACT_HEIGHT_PT / 2.0
        return (x0, center_y - half, x1, center_y + half)
    return (x0, y0 + inset, x1, y1 - inset)


def _fragments_from_ranges(page_text: str, ranges: Sequence[tuple[int, int, str]]) -> list[str]:
    fragments: list[str] = []
    for start, end, _entity in ranges:
        if end <= start or start < 0 or end > len(page_text):
            continue
        fragment = page_text[start:end]
        if fragment.strip():
            fragments.append(fragment)
    return fragments


def _exact_occurrences(haystack: str, needle: str) -> list[tuple[int, int]]:
    if not needle:
        return []
    occurrences: list[tuple[int, int]] = []
    start = 0
    while True:
        index = haystack.find(needle, start)
        if index < 0:
            return occurrences
        end = index + len(needle)
        occurrences.append((index, end))
        start = index + 1


def _merge_ranges(ranges: list[tuple[int, int, str]]) -> list[tuple[int, int, str]]:
    normalized = sorted(
        ((start, end, entity) for start, end, entity in ranges if end > start),
        key=lambda item: (item[0], item[1]),
    )
    if not normalized:
        return []

    merged: list[tuple[int, int, str]] = [normalized[0]]
    for start, end, entity in normalized[1:]:
        last_start, last_end, last_entity = merged[-1]
        if start <= last_end:
            merged[-1] = (last_start, max(last_end, end), last_entity)
        else:
            merged.append((start, end, entity))
    return merged


def _normalized_leftover_text(text: str) -> str:
    folded = unicodedata.normalize("NFKD", text.casefold())
    return "".join(char for char in folded if not unicodedata.combining(char) and not char.isspace())


def _annotation_list(page: Any) -> list[Any]:
    try:
        annots = page.annots()
    except CancellationError:
        raise
    except Exception:
        return []
    if annots is None:
        return []
    try:
        return list(annots)
    except CancellationError:
        raise
    except Exception:
        return []


def _annot_is_link(annot: Any) -> bool:
    kind = getattr(annot, "type", None)
    name = ""
    if isinstance(kind, tuple) and len(kind) > 1:
        name = str(kind[1] or "")
    return name == "Link" or bool(_annot_uri(annot))


def _annot_uri(annot: Any) -> str:
    uri = getattr(annot, "uri", None)
    return str(uri) if uri else ""


def _annot_contents(annot: Any) -> str:
    info = getattr(annot, "info", None) or {}
    if not isinstance(info, dict):
        return ""
    content = info.get("content") or info.get("contents") or ""
    return str(content)


def _link_annot_is_redacted(
    annot: Any,
    *,
    rects: Sequence[Rect],
    needles: Sequence[str],
    overlap_padding: float,
) -> bool:
    haystack = " ".join(part for part in (_annot_uri(annot), _annot_contents(annot)) if part).lower()
    if haystack and any(needle in haystack for needle in needles):
        return True

    annot_rect = _annot_rect(annot)
    if annot_rect is None or not rects:
        return False
    return any(_rects_overlap(annot_rect, rect, padding=overlap_padding) for rect in rects)


def _annot_rect(annot: Any) -> Rect | None:
    rect = getattr(annot, "rect", None)
    if rect is None:
        return None
    try:
        return (float(rect.x0), float(rect.y0), float(rect.x1), float(rect.y1))
    except CancellationError:
        raise
    except Exception:
        return None


def _rects_overlap(left: Rect, right: Rect, *, padding: float) -> bool:
    left_x0, left_y0, left_x1, left_y1 = left
    right_x0, right_y0, right_x1, right_y1 = right
    padded_left = (
        min(left_x0, left_x1) - padding,
        min(left_y0, left_y1) - padding,
        max(left_x0, left_x1) + padding,
        max(left_y0, left_y1) + padding,
    )
    right_box = (
        min(right_x0, right_x1),
        min(right_y0, right_y1),
        max(right_x0, right_x1),
        max(right_y0, right_y1),
    )
    return not (
        padded_left[2] < right_box[0]
        or right_box[2] < padded_left[0]
        or padded_left[3] < right_box[1]
        or right_box[3] < padded_left[1]
    )
