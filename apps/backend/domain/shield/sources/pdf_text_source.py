from __future__ import annotations

from dataclasses import dataclass

from domain.shield.processing.analysis import TextUnit
from domain.shield.processing.chunking import chunk_text
from domain.shield.processing.segments import SegmentMap, SegmentProjection, TextSegment
from domain.shield.processing.source_lifecycle import ExtractedSource
from domain.shield.scanners.base import ScanDetection


@dataclass(frozen=True)
class PdfPageContent:
    """Extracted MuPDF body text for a single PDF page."""

    page_number: int
    text: str


@dataclass(frozen=True)
class PdfAnnotationText:
    """Extracted text-bearing annotation field from a PDF page."""

    page_number: int
    annotation_index: int
    key: str
    text: str


@dataclass(frozen=True)
class PdfImagePreflight:
    """Cheap embedded-image counts gathered during the initial PDF pass."""

    image_count: int
    image_bytes: int
    pages_with_images: int
    image_probe_errors: int


@dataclass(frozen=True)
class PdfExtractedContent:
    """MuPDF body text, pypdf annotation fields, and image counts from the initial PDF pass."""

    pages: list[PdfPageContent]
    annotation_texts: list[PdfAnnotationText]
    image_preflight: PdfImagePreflight


@dataclass(frozen=True)
class PdfTextUnitBuildResult:
    """Lifecycle source plus scheduling metadata for PDF text analysis."""

    source: ExtractedSource[PdfExtractedContent]
    chunk_count: int
    scheduler_mode: str

    @property
    def text_units(self) -> list[TextUnit]:
        return list(self.source.text_units)

    @property
    def source_text_by_id(self) -> dict[str, str]:
        return dict(self.source.source_text_by_id)

    @property
    def segment_map(self) -> SegmentMap:
        return self.source.segment_map


def annotation_source_id(annotation: PdfAnnotationText) -> str:
    key = annotation.key.lstrip("/")
    return f"page:{annotation.page_number}:annotation:{annotation.annotation_index}:{key}"


def build_pdf_text_source(
    *,
    content: PdfExtractedContent,
    scheduler_mode: str,
) -> PdfTextUnitBuildResult:
    text_units: list[TextUnit] = []
    source_text_by_id = {f"page:{page.page_number}": page.text for page in content.pages}
    segments_by_unit_id: dict[str, list[TextSegment]] = {}
    chunk_count = 0

    for page in content.pages:
        page_text = page.text or ""
        if not page_text.strip():
            continue

        page_source_id = f"page:{page.page_number}"
        page_chunks = chunk_text(page_text) if scheduler_mode == "chunk" else []
        if not page_chunks or (len(page_chunks) == 1 and page_chunks[0].offset == 0):
            chunk_count += 1
            text_units.append(
                TextUnit(
                    text=page_text,
                    source_type="pdf_page",
                    source_id=page_source_id,
                    metadata={
                        "page_number": page.page_number,
                        "chunk_index": 0,
                        "page_source_id": page_source_id,
                    },
                )
            )
            segments_by_unit_id[page_source_id] = [
                TextSegment(
                    source_id=page_source_id,
                    start=0,
                    end=len(page_text),
                    metadata={"page_number": page.page_number},
                )
            ]
            continue

        for chunk_index, chunk in enumerate(page_chunks):
            chunk_count += 1
            chunk_source_id = f"{page_source_id}:chunk:{chunk_index}"
            source_text_by_id[chunk_source_id] = chunk.text
            text_units.append(
                TextUnit(
                    text=chunk.text,
                    source_type="pdf_page",
                    source_id=chunk_source_id,
                    metadata={
                        "page_number": page.page_number,
                        "chunk_index": chunk_index,
                        "page_source_id": page_source_id,
                    },
                )
            )
            segments_by_unit_id[chunk_source_id] = [
                TextSegment(
                    source_id=page_source_id,
                    start=0,
                    end=len(chunk.text),
                    source_start=chunk.offset,
                    metadata={
                        "page_number": page.page_number,
                        "chunk_index": chunk_index,
                    },
                )
            ]

    for annotation in content.annotation_texts:
        source_id = annotation_source_id(annotation)
        source_text_by_id[source_id] = annotation.text
        text_units.append(
            TextUnit(
                text=annotation.text,
                source_type="pdf_annotation",
                source_id=source_id,
                metadata={
                    "page_number": annotation.page_number,
                    "annotation_index": annotation.annotation_index,
                    "annotation_key": annotation.key,
                },
            )
        )
        segments_by_unit_id[source_id] = [
            TextSegment(
                source_id=source_id,
                start=0,
                end=len(annotation.text),
                metadata={
                    "page_number": annotation.page_number,
                    "annotation_index": annotation.annotation_index,
                    "annotation_key": annotation.key,
                },
            )
        ]

    source = ExtractedSource(
        source_type="pdf",
        source_id="pdf",
        document=content,
        text_units=tuple(text_units),
        source_text_by_id=source_text_by_id,
        segment_map=SegmentMap.from_segments(segments_by_unit_id),
        metadata={
            "page_count": len(content.pages),
            "annotation_count": len(content.annotation_texts),
            "chunk_count": chunk_count,
            "scheduler_mode": scheduler_mode,
        },
    )
    return PdfTextUnitBuildResult(
        source=source,
        chunk_count=chunk_count,
        scheduler_mode=scheduler_mode,
    )


def project_pdf_detection(
    *,
    segment_map: SegmentMap,
    unit_id: str,
    detection: ScanDetection,
) -> tuple[SegmentProjection, ...]:
    return segment_map.project_span(
        unit_id=unit_id,
        start=detection.start,
        end=detection.end,
    )
