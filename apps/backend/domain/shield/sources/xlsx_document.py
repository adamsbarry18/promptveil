from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from io import BytesIO
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile, ZipInfo

from defusedxml import ElementTree as DefusedET

from core.cancellation import raise_if_cancelled
from domain.shield.config import get_shield_bundle

SHEET_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
XML_NS = "http://www.w3.org/XML/1998/namespace"
NS = {"x": SHEET_NS}
_SENSITIVE_NUMERIC_CELL_RE = re.compile(r"^\d{9,19}$")

# Keep SpreadsheetML as the default namespace when serializing XML.
ET.register_namespace("", SHEET_NS)


@dataclass
class XlsxSharedStringContext:
    """In-memory shared string entry with text node references."""

    index: int
    item: ET.Element
    text: str
    text_nodes: list[ET.Element]


@dataclass
class XlsxCellContext:
    """Extracted worksheet cell text and references for replacement."""

    source_id: str
    part_path: str
    cell_ref: str
    text: str
    cell: ET.Element
    shared_string_index: int | None = None


@dataclass
class XlsxDocument:
    """Parsed XLSX package state used by extraction and rendering."""

    original_bytes: bytes
    entries: dict[str, bytes]
    infos: list[ZipInfo]
    shared_root: ET.Element | None
    shared_strings: list[XlsxSharedStringContext]
    worksheet_roots: dict[str, ET.Element]
    cell_contexts: dict[str, XlsxCellContext]
    ordered_cell_contexts: list[XlsxCellContext]


def extract_xlsx_document(xlsx_bytes: bytes) -> XlsxDocument:
    entries, infos = _read_xlsx_entries(xlsx_bytes)
    if "xl/workbook.xml" not in entries:
        raise ValueError("Invalid XLSX: missing xl/workbook.xml")

    shared_root: ET.Element | None = None
    shared_strings: list[XlsxSharedStringContext] = []
    if "xl/sharedStrings.xml" in entries:
        shared_root, shared_strings = _extract_shared_string_contexts(entries["xl/sharedStrings.xml"])

    worksheet_roots: dict[str, ET.Element] = {}
    cell_contexts: dict[str, XlsxCellContext] = {}
    ordered_cell_contexts: list[XlsxCellContext] = []

    for part_path, part_bytes in entries.items():
        if not _is_worksheet_part(part_path):
            continue

        try:
            root = DefusedET.fromstring(part_bytes)
        except ET.ParseError as exc:
            raise ValueError(f"Invalid XML in XLSX part {part_path}: {exc}") from exc

        worksheet_roots[part_path] = root
        contexts = _extract_cell_contexts(
            root,
            part_path=part_path,
            shared_strings=shared_strings,
        )
        cell_contexts.update(contexts)
        ordered_cell_contexts.extend(contexts.values())

    return XlsxDocument(
        original_bytes=xlsx_bytes,
        entries=entries,
        infos=infos,
        shared_root=shared_root,
        shared_strings=shared_strings,
        worksheet_roots=worksheet_roots,
        cell_contexts=cell_contexts,
        ordered_cell_contexts=ordered_cell_contexts,
    )


def render_xlsx_document(
    document: XlsxDocument,
    replacements_by_source_id: Mapping[str, str],
) -> bytes:
    if not replacements_by_source_id:
        return document.original_bytes

    modified = False
    modified_worksheet_parts: set[str] = set()
    shared_replacements: dict[int, str] = {}

    for source_id, replacement in replacements_by_source_id.items():
        context = document.cell_contexts.get(source_id)
        if context is None:
            continue

        if context.shared_string_index is not None:
            shared_replacements.setdefault(context.shared_string_index, replacement)
            continue

        _replace_cell_text(context.cell, replacement)
        modified_worksheet_parts.add(context.part_path)
        modified = True

    for index, replacement in shared_replacements.items():
        if index < 0 or index >= len(document.shared_strings):
            continue
        _replace_shared_string_text(document.shared_strings[index], replacement)
        modified = True

    if not modified:
        return document.original_bytes

    modified_entries = dict(document.entries)
    for part_path in modified_worksheet_parts:
        root = document.worksheet_roots.get(part_path)
        if root is not None:
            modified_entries[part_path] = _serialize_xml(root)

    if document.shared_root is not None and shared_replacements:
        modified_entries["xl/sharedStrings.xml"] = _serialize_xml(document.shared_root)

    return _write_xlsx_entries(modified_entries, document.infos)


def _extract_shared_string_contexts(
    shared_strings_bytes: bytes,
) -> tuple[ET.Element, list[XlsxSharedStringContext]]:
    try:
        root = DefusedET.fromstring(shared_strings_bytes)
    except ET.ParseError as exc:
        raise ValueError(f"Invalid XML in XLSX part xl/sharedStrings.xml: {exc}") from exc

    contexts: list[XlsxSharedStringContext] = []
    for index, item in enumerate(root.findall(".//x:si", NS)):
        text_nodes = item.findall(".//x:t", NS)
        contexts.append(
            XlsxSharedStringContext(
                index=index,
                item=item,
                text="".join(node.text or "" for node in text_nodes),
                text_nodes=text_nodes,
            )
        )
    return root, contexts


def _extract_cell_contexts(
    root: ET.Element,
    *,
    part_path: str,
    shared_strings: list[XlsxSharedStringContext],
) -> dict[str, XlsxCellContext]:
    contexts: dict[str, XlsxCellContext] = {}
    cells = root.findall(".//x:c", NS)
    for cell_index, cell in enumerate(cells):
        cell_ref = cell.attrib.get("r", f"cell-{cell_index}")
        source_id = f"{part_path}:{cell_ref}"
        cell_text, shared_string_index = _extract_cell_text(
            cell,
            part_path=part_path,
            cell_ref=cell_ref,
            shared_strings=shared_strings,
        )
        if cell_text is None:
            continue

        contexts[source_id] = XlsxCellContext(
            source_id=source_id,
            part_path=part_path,
            cell_ref=cell_ref,
            text=cell_text,
            cell=cell,
            shared_string_index=shared_string_index,
        )
    return contexts


def _extract_cell_text(
    cell: ET.Element,
    *,
    part_path: str,
    cell_ref: str,
    shared_strings: list[XlsxSharedStringContext],
) -> tuple[str | None, int | None]:
    cell_type = (cell.attrib.get("t") or "").strip()

    if cell_type == "s":
        value_text = (cell.findtext("x:v", default="", namespaces=NS) or "").strip()
        if not value_text:
            return None, None

        try:
            shared_index = int(value_text)
        except ValueError as exc:
            raise ValueError(
                f"Invalid shared string index '{value_text}' in XLSX cell {part_path}:{cell_ref}"
            ) from exc

        if shared_index < 0 or shared_index >= len(shared_strings):
            raise ValueError(f"Shared string index out of bounds in XLSX cell {part_path}:{cell_ref}")
        return shared_strings[shared_index].text, shared_index

    if cell_type == "inlineStr":
        text_nodes = cell.findall(".//x:is//x:t", NS)
        return "".join(node.text or "" for node in text_nodes), None

    if cell_type == "str":
        return cell.findtext("x:v", default="", namespaces=NS) or "", None

    if cell_type in ("", "n"):
        value_text = (cell.findtext("x:v", default="", namespaces=NS) or "").strip()
        if _SENSITIVE_NUMERIC_CELL_RE.fullmatch(value_text):
            return value_text, None

    return None, None


def _replace_cell_text(cell: ET.Element, sanitized_text: str) -> None:
    removable_tags = {
        f"{{{SHEET_NS}}}f",
        f"{{{SHEET_NS}}}v",
        f"{{{SHEET_NS}}}is",
    }
    for child in list(cell):
        if child.tag in removable_tags:
            cell.remove(child)

    cell.set("t", "inlineStr")
    is_node = ET.SubElement(cell, f"{{{SHEET_NS}}}is")
    text_node = ET.SubElement(is_node, f"{{{SHEET_NS}}}t")
    _set_text_node_text(text_node, sanitized_text)


def _replace_shared_string_text(context: XlsxSharedStringContext, sanitized_text: str) -> None:
    if context.text_nodes:
        _set_text_node_text(context.text_nodes[0], sanitized_text)
        for text_node in context.text_nodes[1:]:
            _set_text_node_text(text_node, "")
        return

    text_node = ET.SubElement(context.item, f"{{{SHEET_NS}}}t")
    _set_text_node_text(text_node, sanitized_text)


def _set_text_node_text(text_node: ET.Element, value: str) -> None:
    text_node.text = value
    preserve = value.startswith((" ", "\t")) or value.endswith((" ", "\t")) or "\n" in value
    space_key = f"{{{XML_NS}}}space"
    if preserve:
        text_node.set(space_key, "preserve")
    else:
        text_node.attrib.pop(space_key, None)


def _is_worksheet_part(part_path: str) -> bool:
    return part_path.startswith("xl/worksheets/") and part_path.endswith(".xml")


def _read_xlsx_entries(xlsx_bytes: bytes) -> tuple[dict[str, bytes], list[ZipInfo]]:
    try:
        with ZipFile(BytesIO(xlsx_bytes), "r") as zip_file:
            infos = zip_file.infolist()
            _validate_xlsx_archive(infos)
            entries: dict[str, bytes] = {}
            for info in infos:
                raise_if_cancelled()
                entries[info.filename] = zip_file.read(info.filename)
            return entries, infos
    except BadZipFile as exc:
        raise ValueError(f"Invalid XLSX payload: {exc}") from exc


def _validate_xlsx_archive(infos: list[ZipInfo]) -> None:
    limits = get_shield_bundle().resource_limits
    if len(infos) > limits.max_xlsx_entries:
        raise ValueError(
            f"XLSX archive has too many entries ({len(infos)} > {limits.max_xlsx_entries})."
        )
    uncompressed_bytes = sum(max(0, info.file_size) for info in infos)
    if uncompressed_bytes > limits.max_xlsx_uncompressed_bytes:
        raise ValueError(
            "XLSX uncompressed content exceeds limit "
            f"({uncompressed_bytes} > {limits.max_xlsx_uncompressed_bytes})."
        )
    compressed_bytes = sum(max(0, info.compress_size) for info in infos)
    compression_ratio = uncompressed_bytes / max(compressed_bytes, 1)
    if compression_ratio > limits.max_xlsx_compression_ratio:
        raise ValueError(
            "XLSX compression ratio exceeds limit "
            f"({compression_ratio:.1f} > {limits.max_xlsx_compression_ratio:g})."
        )


def _serialize_xml(root: ET.Element) -> bytes:
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _write_xlsx_entries(entries: dict[str, bytes], infos: list[ZipInfo]) -> bytes:
    output = BytesIO()
    with ZipFile(output, "w") as zip_file:
        for info in infos:
            zip_file.writestr(info, entries[info.filename])
    return output.getvalue()
