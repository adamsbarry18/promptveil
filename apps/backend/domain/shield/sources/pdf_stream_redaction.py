"""PDF annotation field drop primitives."""

from __future__ import annotations

from io import BytesIO
from typing import Any

from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    ArrayObject,
    DictionaryObject,
    NameObject,
    TextStringObject,
)

from core.cancellation import CancellationError
from domain.shield.sources.pdf_text_source import PdfAnnotationText


def merge_ranges(ranges: list[tuple[int, int, str]]) -> list[tuple[int, int, str]]:
    """Merge and normalize character ranges, preserving entity type of the first range."""
    normalized = sorted(
        ((start, end, entity) for start, end, entity in ranges if end > start),
        key=lambda r: (r[0], r[1]),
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


def annotation_value_to_text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        return str(value)
    if isinstance(value, bytes):
        return value.decode("latin-1", errors="ignore")
    return str(value)


def _resolved_pdf_object(value: Any) -> Any:
    if value is None:
        return None
    get_object = getattr(value, "get_object", None)
    if get_object is None:
        return value
    return get_object()


def _clear_pdf_key(obj: Any, key: str) -> None:
    try:
        present = key in obj
    except CancellationError:
        raise
    except Exception:
        present = True
    if not present:
        return
    try:
        del obj[key]
        return
    except CancellationError:
        raise
    except Exception:
        pass
    try:
        obj[NameObject(key)] = TextStringObject("") if key == "/V" else DictionaryObject()
    except CancellationError:
        raise
    except Exception:
        return


def _clear_field_value_and_appearance(obj: Any) -> None:
    _clear_pdf_key(obj, "/V")
    _clear_pdf_key(obj, "/AP")


def _clear_annotation_field_chain(annotation_obj: Any) -> None:
    seen: set[int] = set()
    current = annotation_obj
    while current is not None:
        ident = id(current)
        if ident in seen:
            break
        seen.add(ident)
        _clear_field_value_and_appearance(current)
        try:
            current = _resolved_pdf_object(current.get("/Parent"))
        except CancellationError:
            raise
        except Exception:
            break


def _drop_annotation_indices(*, page: Any, drop_indices: set[int]) -> None:
    annots = page.get("/Annots")
    if annots is None:
        return
    try:
        kept = ArrayObject([ref for index, ref in enumerate(annots) if index not in drop_indices])
    except CancellationError:
        raise
    except Exception:
        page[NameObject("/Annots")] = ArrayObject()
        return
    page[NameObject("/Annots")] = kept


def redact_pdf_annotation_texts(
    *,
    pdf_bytes: bytes,
    annotation_ranges_by_source: dict[str, list[tuple[int, int, str]]],
    annotation_by_source: dict[str, PdfAnnotationText],
) -> bytes:
    """Drop page annotations that carry detections and clear field values.

    A hit on a scanned annotation key removes that annotation from the page
    ``/Annots`` array and clears ``/V`` and ``/AP`` on the object and its
    ``/Parent`` chain. If an annotation cannot be dropped, the page
    ``/Annots`` array is emptied.
    """
    if not annotation_ranges_by_source:
        return pdf_bytes

    reader = PdfReader(BytesIO(pdf_bytes))
    writer = PdfWriter()
    writer.append_pages_from_reader(reader)

    pages_to_strip_annots: set[int] = set()
    drop_indices_by_page: dict[int, set[int]] = {}
    objects_to_clear: dict[tuple[int, int], Any] = {}
    for source_id, ranges in annotation_ranges_by_source.items():
        if not merge_ranges(ranges):
            continue
        annotation = annotation_by_source.get(source_id)
        if annotation is None:
            continue

        page_index = annotation.page_number - 1
        if page_index < 0 or page_index >= len(writer.pages):
            continue

        page = writer.pages[page_index]
        annots = page.get("/Annots")
        if annots is None:
            pages_to_strip_annots.add(page_index)
            continue

        try:
            if annotation.annotation_index >= len(annots):
                pages_to_strip_annots.add(page_index)
                continue
            annotation_obj = _resolved_pdf_object(annots[annotation.annotation_index])
        except CancellationError:
            raise
        except Exception:
            pages_to_strip_annots.add(page_index)
            continue

        if annotation_obj is None:
            pages_to_strip_annots.add(page_index)
            continue

        drop_indices_by_page.setdefault(page_index, set()).add(annotation.annotation_index)
        objects_to_clear[(page_index, annotation.annotation_index)] = annotation_obj

    if not pages_to_strip_annots and not drop_indices_by_page:
        return pdf_bytes

    for annotation_obj in objects_to_clear.values():
        _clear_annotation_field_chain(annotation_obj)

    for page_index in pages_to_strip_annots:
        if page_index < 0 or page_index >= len(writer.pages):
            continue
        writer.pages[page_index][NameObject("/Annots")] = ArrayObject()

    for page_index, drop_indices in drop_indices_by_page.items():
        if page_index in pages_to_strip_annots:
            continue
        if page_index < 0 or page_index >= len(writer.pages):
            continue
        _drop_annotation_indices(page=writer.pages[page_index], drop_indices=drop_indices)

    output = BytesIO()
    writer.write(output)
    return output.getvalue()
