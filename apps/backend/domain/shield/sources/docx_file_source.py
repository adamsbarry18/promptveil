"""Native DOCX (Word) extraction, analysis, and in-place redaction."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from io import BytesIO
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile, ZipInfo

from defusedxml import ElementTree as DefusedET

from core.cancellation import raise_if_cancelled
from domain.shield.config import get_shield_bundle
from domain.shield.core.models import ScanProfile
from domain.shield.processing.analysis import (
    TextUnit,
    TextUnitProgressUpdate,
    analyze_text_units,
    filter_detections_for_redaction,
)
from domain.shield.processing.anonymizers import default_anonymizer
from domain.shield.processing.segments import TextSegment
from domain.shield.scanners.base import ScanDetection

WORD_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
XML_NS = "http://www.w3.org/XML/1998/namespace"
NS = {"w": WORD_NS}
_BATCH_SEPARATOR = "\n"

ET.register_namespace("w", WORD_NS)


@dataclass
class DocxParagraphContext:
    source_id: str
    part_path: str
    text: str
    text_nodes: list[ET.Element]


@dataclass(frozen=True)
class DocxShieldAnalysisResult:
    """Shield analysis result for DOCX documents."""

    scan_detections: list[ScanDetection]
    overall_risk_score: float
    sanitized_docx_bytes: bytes
    source_text_by_id: dict[str, str]


def _batch_max_chars() -> int:
    return max(1, get_shield_bundle().chunking.default_chunk_size)


def _is_word_text_part(part_path: str) -> bool:
    if part_path == "word/document.xml":
        return True
    return part_path.startswith(("word/header", "word/footer")) and part_path.endswith(".xml")


def _validate_docx_archive(infos: list[ZipInfo]) -> None:
    limits = get_shield_bundle().resource_limits
    if len(infos) > limits.max_xlsx_entries:
        raise ValueError(
            f"DOCX archive has too many entries ({len(infos)} > {limits.max_xlsx_entries})."
        )
    uncompressed_bytes = sum(max(0, info.file_size) for info in infos)
    if uncompressed_bytes > limits.max_xlsx_uncompressed_bytes:
        raise ValueError(
            "DOCX uncompressed content exceeds limit "
            f"({uncompressed_bytes} > {limits.max_xlsx_uncompressed_bytes})."
        )
    compressed_bytes = sum(max(0, info.compress_size) for info in infos)
    compression_ratio = uncompressed_bytes / max(compressed_bytes, 1)
    if compression_ratio > limits.max_xlsx_compression_ratio:
        raise ValueError(
            "DOCX compression ratio exceeds limit "
            f"({compression_ratio:.1f} > {limits.max_xlsx_compression_ratio:g})."
        )


def _read_docx_entries(docx_bytes: bytes) -> tuple[dict[str, bytes], list[ZipInfo]]:
    try:
        with ZipFile(BytesIO(docx_bytes), "r") as zip_file:
            infos = zip_file.infolist()
            _validate_docx_archive(infos)
            entries: dict[str, bytes] = {}
            for info in infos:
                raise_if_cancelled()
                entries[info.filename] = zip_file.read(info.filename)
            return entries, infos
    except BadZipFile as exc:
        raise ValueError(f"Invalid DOCX payload: {exc}") from exc


def _to_batched_text_units(
    contexts: list[DocxParagraphContext],
) -> tuple[list[TextUnit], dict[str, list[TextSegment]]]:
    text_units: list[TextUnit] = []
    segments_by_source_id: dict[str, list[TextSegment]] = {}
    batch_index = 0
    current_parts: list[str] = []
    current_segments: list[TextSegment] = []
    current_length = 0

    def flush_batch() -> None:
        nonlocal batch_index, current_parts, current_segments, current_length
        if not current_segments:
            return
        unit_id = f"docx:batch:{batch_index}"
        text_units.append(
            TextUnit(
                text="".join(current_parts),
                source_type="docx",
                source_id=unit_id,
                metadata={"paragraph_count": len(current_segments)},
            )
        )
        segments_by_source_id[unit_id] = list(current_segments)
        batch_index += 1
        current_parts = []
        current_segments = []
        current_length = 0

    max_chars = _batch_max_chars()
    for ctx in contexts:
        separator = _BATCH_SEPARATOR if current_parts else ""
        projected_length = current_length + len(separator) + len(ctx.text)
        if current_parts and projected_length > max_chars:
            flush_batch()
            separator = ""
        if separator:
            current_parts.append(separator)
            current_length += len(separator)
        start = current_length
        end = start + len(ctx.text)
        current_parts.append(ctx.text)
        current_length = end
        current_segments.append(TextSegment(source_id=ctx.source_id, start=start, end=end))

    flush_batch()
    return text_units, segments_by_source_id


def _set_text_node(node: ET.Element, value: str) -> None:
    node.text = value
    preserve = value.startswith((" ", "\t")) or value.endswith((" ", "\t")) or "\n" in value
    space_key = f"{{{XML_NS}}}space"
    if preserve:
        node.set(space_key, "preserve")
    else:
        node.attrib.pop(space_key, None)


def _split_paragraph_lines(paragraph: ET.Element) -> list[list[ET.Element]]:
    """Split a paragraph's <w:t> nodes into visual lines separated by <w:br/> or <w:cr/>."""
    lines: list[list[ET.Element]] = []
    current_nodes: list[ET.Element] = []
    t_tag = f"{{{WORD_NS}}}t"
    p_tag = f"{{{WORD_NS}}}p"
    break_tags = (f"{{{WORD_NS}}}br", f"{{{WORD_NS}}}cr")

    def walk(element: ET.Element) -> None:
        nonlocal current_nodes
        for child in element:
            if child.tag == p_tag:
                # Skip nested paragraphs (e.g. text boxes); root.findall(".//w:p") visits them.
                continue
            if child.tag == t_tag:
                current_nodes.append(child)
                continue
            if child.tag in break_tags:
                if current_nodes:
                    lines.append(current_nodes)
                    current_nodes = []
                continue
            walk(child)

    walk(paragraph)
    if current_nodes:
        lines.append(current_nodes)
    return lines


def _anonymize_paragraph(text: str, detections: list[ScanDetection]) -> str:
    if not detections:
        return text
    return default_anonymizer.anonymize(text, detections)


def analyze_docx_with_shield(
    *,
    profile: ScanProfile,
    docx_bytes: bytes,
    text_unit_progress_callback: Callable[[TextUnitProgressUpdate], None] | None = None,
) -> DocxShieldAnalysisResult:
    """Analyze and redact text in DOCX body, headers, and footers."""
    entries, infos = _read_docx_entries(docx_bytes)
    if "word/document.xml" not in entries:
        raise ValueError("Invalid DOCX: missing word/document.xml")

    xml_roots: dict[str, ET.Element] = {}
    contexts: list[DocxParagraphContext] = []
    contexts_by_id: dict[str, DocxParagraphContext] = {}

    for part_path, part_bytes in entries.items():
        if not _is_word_text_part(part_path):
            continue
        try:
            root = DefusedET.fromstring(part_bytes)
        except ET.ParseError as exc:
            raise ValueError(f"Invalid XML in DOCX part {part_path}: {exc}") from exc
        xml_roots[part_path] = root

        for idx, paragraph in enumerate(root.findall(".//w:p", NS)):
            lines = _split_paragraph_lines(paragraph)
            if not lines:
                continue
            for line_idx, text_nodes in enumerate(lines):
                text = "".join(node.text or "" for node in text_nodes)
                if not text.strip():
                    continue
                source_id = (
                    f"{part_path}:p:{idx}" if len(lines) == 1 else f"{part_path}:p:{idx}:l:{line_idx}"
                )
                ctx = DocxParagraphContext(
                    source_id=source_id,
                    part_path=part_path,
                    text=text,
                    text_nodes=text_nodes,
                )
                contexts.append(ctx)
                contexts_by_id[source_id] = ctx

    source_text_by_id = {ctx.source_id: ctx.text for ctx in contexts}
    if not contexts:
        return DocxShieldAnalysisResult(
            scan_detections=[],
            overall_risk_score=0.0,
            sanitized_docx_bytes=docx_bytes,
            source_text_by_id=source_text_by_id,
        )

    text_units, segments_by_unit = _to_batched_text_units(contexts)
    unit_analysis = analyze_text_units(
        text_units=text_units,
        profile=profile,
        progress_callback=text_unit_progress_callback,
    )

    detections_by_id: dict[str, list[ScanDetection]] = defaultdict(list)
    overall_risk_score = 0.0
    for ua in unit_analysis.unit_analyses:
        segments = segments_by_unit.get(ua.text_unit.source_id, [])
        for det in ua.scan_result.scan_detections:
            for seg in segments:
                overlap_start = max(det.start, seg.start)
                overlap_end = min(det.end, seg.end)
                if overlap_start >= overlap_end:
                    continue
                detections_by_id[seg.source_id].append(
                    ScanDetection(
                        start=overlap_start - seg.start,
                        end=overlap_end - seg.start,
                        entity=det.entity,
                        score=det.score,
                        explanation=det.explanation,
                        metadata={
                            **(det.metadata or {}),
                            "source_id": seg.source_id,
                            "language": ua.detected_language,
                        },
                    )
                )
                overall_risk_score = max(overall_risk_score, float(ua.scan_result.risk_score))

    scan_detections: list[ScanDetection] = []
    modified_parts: set[str] = set()
    for ctx in contexts:
        dets = sorted(
            detections_by_id.get(ctx.source_id, []),
            key=lambda d: (d.start, d.end, d.entity),
        )
        if not dets:
            continue
        scan_detections.extend(dets)
        to_redact = filter_detections_for_redaction(dets, profile)
        if not to_redact:
            continue
        sanitized = _anonymize_paragraph(ctx.text, to_redact)
        _set_text_node(ctx.text_nodes[0], sanitized)
        for extra_node in ctx.text_nodes[1:]:
            _set_text_node(extra_node, "")
        modified_parts.add(ctx.part_path)

    sanitized_bytes = docx_bytes
    if modified_parts:
        modified_entries = dict(entries)
        for part_path in modified_parts:
            modified_entries[part_path] = ET.tostring(
                xml_roots[part_path],
                encoding="utf-8",
                xml_declaration=True,
            )
        output = BytesIO()
        with ZipFile(output, "w") as zip_file:
            for info in infos:
                zip_file.writestr(info, modified_entries[info.filename])
        sanitized_bytes = output.getvalue()

    return DocxShieldAnalysisResult(
        scan_detections=scan_detections,
        overall_risk_score=overall_risk_score,
        sanitized_docx_bytes=sanitized_bytes,
        source_text_by_id=source_text_by_id,
    )
