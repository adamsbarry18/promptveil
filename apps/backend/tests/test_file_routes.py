from __future__ import annotations

import base64
import io
import json
import zipfile

import fitz
import pytest
from fastapi.testclient import TestClient


def _build_pdf_bytes(text: str) -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), text, fontsize=12)
    try:
        return doc.tobytes()
    finally:
        doc.close()


def _build_minimal_xlsx_bytes(cell_text: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "[Content_Types].xml",
            (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                '<Default Extension="rels" '
                'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                '<Default Extension="xml" ContentType="application/xml"/>'
                '<Override PartName="/xl/workbook.xml" '
                'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                '<Override PartName="/xl/worksheets/sheet1.xml" '
                'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                '<Override PartName="/xl/sharedStrings.xml" '
                'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/>'
                "</Types>"
            ),
        )
        zf.writestr(
            "_rels/.rels",
            (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" '
                'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
                'Target="xl/workbook.xml"/>'
                "</Relationships>"
            ),
        )
        zf.writestr(
            "xl/workbook.xml",
            (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                '<sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets>'
                "</workbook>"
            ),
        )
        zf.writestr(
            "xl/_rels/workbook.xml.rels",
            (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" '
                'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
                'Target="worksheets/sheet1.xml"/>'
                '<Relationship Id="rId2" '
                'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" '
                'Target="sharedStrings.xml"/>'
                "</Relationships>"
            ),
        )
        zf.writestr(
            "xl/sharedStrings.xml",
            (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                'count="1" uniqueCount="1">'
                f"<si><t>{cell_text}</t></si>"
                "</sst>"
            ),
        )
        zf.writestr(
            "xl/worksheets/sheet1.xml",
            (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                '<sheetData><row r="1"><c r="A1" t="s"><v>0</v></c></row></sheetData>'
                "</worksheet>"
            ),
        )
    return buf.getvalue()


def test_analyze_text_file_redacts_banned_word(client: TestClient) -> None:
    policies = [
        {
            "id": "custom-secret",
            "name": "Custom Secret",
            "action": "sanitize",
            "severity": "high",
            "data_category": "business_information",
            "enabled": True,
            "entities": [],
            "banned_words": ["CONFIDENTIAL_ALPHA"],
            "regex_patterns": [],
        }
    ]
    response = client.post(
        "/api/v1/shield/analyze-files",
        data={"policies_json": json.dumps(policies)},
        files={"files": ("notes.txt", b"Header: CONFIDENTIAL_ALPHA details.", "text/plain")},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["action"] == "sanitize"
    assert len(body["scan_detections"]) >= 1
    assert len(body["outputs"]) == 1
    artifacts = body["outputs"][0]["artifacts"]
    assert len(artifacts) == 1
    assert artifacts[0]["kind"] == "inline_base64"
    decoded = base64.b64decode(artifacts[0]["inline_base64"]).decode("utf-8")
    assert "CONFIDENTIAL_ALPHA" not in decoded


def test_analyze_csv_and_json_files_sanitize(client: TestClient) -> None:
    policies = [
        {
            "id": "custom-token",
            "name": "Custom Token",
            "action": "sanitize",
            "severity": "high",
            "data_category": "secret",
            "enabled": True,
            "entities": [],
            "banned_words": ["TOKEN_CSV_123", "TOKEN_JSON_456"],
            "regex_patterns": [],
        }
    ]

    csv_resp = client.post(
        "/api/v1/shield/analyze-files",
        data={"policies_json": json.dumps(policies)},
        files={"files": ("data.csv", b"name,secret\nalice,TOKEN_CSV_123\n", "text/csv")},
    )
    assert csv_resp.status_code == 200
    csv_body = csv_resp.json()
    assert csv_body["action"] == "sanitize"
    csv_bytes = base64.b64decode(csv_body["outputs"][0]["artifacts"][0]["inline_base64"])
    assert b"TOKEN_CSV_123" not in csv_bytes

    json_resp = client.post(
        "/api/v1/shield/analyze-files",
        data={"policies_json": json.dumps(policies)},
        files={
            "files": (
                "payload.json",
                json.dumps({"user": "alice", "apiKey": "TOKEN_JSON_456"}).encode("utf-8"),
                "application/json",
            )
        },
    )
    assert json_resp.status_code == 200
    json_body = json_resp.json()
    assert json_body["action"] == "sanitize"
    json_bytes = base64.b64decode(json_body["outputs"][0]["artifacts"][0]["inline_base64"])
    assert b"TOKEN_JSON_456" not in json_bytes


def test_analyze_pdf_redacts_sensitive_text(client: TestClient) -> None:
    pdf_bytes = _build_pdf_bytes("Contract secret: CONFIDENTIAL_PDF_9988")
    policies = [
        {
            "id": "pdf-secret",
            "name": "PDF Secret",
            "action": "sanitize",
            "severity": "high",
            "data_category": "business_information",
            "enabled": True,
            "entities": [],
            "banned_words": ["CONFIDENTIAL_PDF_9988"],
            "regex_patterns": [],
        }
    ]

    response = client.post(
        "/api/v1/shield/analyze-files",
        data={"policies_json": json.dumps(policies)},
        files={"files": ("contract.pdf", pdf_bytes, "application/pdf")},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["action"] == "sanitize"
    assert len(body["scan_detections"]) >= 1
    artifact = body["outputs"][0]["artifacts"][0]
    assert artifact["kind"] == "inline_base64"
    redacted_bytes = base64.b64decode(artifact["inline_base64"])
    assert redacted_bytes.startswith(b"%PDF-")

    redacted_doc = fitz.open(stream=redacted_bytes, filetype="pdf")
    try:
        extracted = "\n".join(page.get_text() for page in redacted_doc)
    finally:
        redacted_doc.close()
    assert "CONFIDENTIAL_PDF_9988" not in extracted


def test_analyze_xlsx_redacts_shared_string(client: TestClient) -> None:
    xlsx_bytes = _build_minimal_xlsx_bytes("CONFIDENTIAL_SHEET_7766")
    policies = [
        {
            "id": "xlsx-secret",
            "name": "XLSX Secret",
            "action": "sanitize",
            "severity": "high",
            "data_category": "business_information",
            "enabled": True,
            "entities": [],
            "banned_words": ["CONFIDENTIAL_SHEET_7766"],
            "regex_patterns": [],
        }
    ]

    response = client.post(
        "/api/v1/shield/analyze-files",
        data={"policies_json": json.dumps(policies)},
        files={
            "files": (
                "budget.xlsx",
                xlsx_bytes,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["action"] == "sanitize"
    assert len(body["scan_detections"]) >= 1
    artifact = body["outputs"][0]["artifacts"][0]
    assert artifact["kind"] == "inline_base64"
    redacted_bytes = base64.b64decode(artifact["inline_base64"])
    with zipfile.ZipFile(io.BytesIO(redacted_bytes), "r") as zf:
        xml_contents = b"".join(zf.read(name) for name in zf.namelist() if name.endswith(".xml"))
    assert b"CONFIDENTIAL_SHEET_7766" not in xml_contents


def test_analyze_files_stream_emits_result(client: TestClient) -> None:
    policies = [
        {
            "id": "custom-word",
            "name": "Word Rule",
            "action": "alert",
            "enabled": True,
            "entities": [],
            "banned_words": ["ACME_SECRET"],
            "regex_patterns": [],
        }
    ]
    with client.stream(
        "POST",
        "/api/v1/shield/analyze-files/stream",
        data={"policies_json": json.dumps(policies)},
        files={"files": ("report.txt", b"Report mentions ACME_SECRET.", "text/plain")},
    ) as response:
        assert response.status_code == 200
        assert "text/event-stream" in response.headers.get("content-type", "")
        text = "".join(response.iter_text())
        assert "event: result" in text
        assert "event: done" in text


def test_analyze_files_rejects_empty_file(client: TestClient) -> None:
    policies = [
        {
            "id": "custom-word",
            "name": "Word Rule",
            "action": "alert",
            "enabled": True,
            "entities": [],
            "banned_words": ["ACME_SECRET"],
            "regex_patterns": [],
        }
    ]
    response = client.post(
        "/api/v1/shield/analyze-files",
        data={"policies_json": json.dumps(policies)},
        files={"files": ("empty.txt", b"", "text/plain")},
    )
    assert response.status_code == 400


def test_image_exif_transpose_and_rgba_white_background() -> None:
    from PIL import Image

    from domain.shield.sources.image_file_source import _open_image, _prepare_image_for_ocr

    # Create a 40x20 JPEG with EXIF orientation 6 (90° CW -> becomes 20x40 upright).
    img = Image.new("RGB", (40, 20), (255, 255, 255))
    exif = Image.Exif()
    exif[274] = 6  # Orientation tag
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif.tobytes())

    opened = _open_image(buf.getvalue())
    assert opened.size == (20, 40)
    assert opened.format == "JPEG"

    # Transparent black-text RGBA PNG should composite onto white, not black.
    rgba = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
    prepared = _prepare_image_for_ocr(rgba)
    assert prepared.mode == "RGB"
    assert prepared.getpixel((5, 5)) == (255, 255, 255)


def test_analyze_xlsx_detects_and_redacts_numeric_sensitive_cells(client: TestClient) -> None:
    buf = io.BytesIO()
    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<sheets><sheet name="Sheet1" sheetId="1"/></sheets></workbook>'
    )
    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        "<sheetData>"
        '<row r="1"><c r="A1"><v>192129933016862</v></c></row>'
        '<row r="2"><c r="A2" t="n"><v>4532015112830366</v></c></row>'
        '<row r="3"><c r="A3"><v>1801.80</v></c></row>'
        '<row r="4"><c r="A4"><v>2025</v></c></row>'
        "</sheetData></worksheet>"
    )
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("xl/workbook.xml", workbook_xml)
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)

    policies = [
        {
            "id": "ids",
            "name": "IDs",
            "action": "block",
            "enabled": True,
            "entities": ["FR_NIR", "CREDIT_CARD"],
            "banned_words": [],
            "regex_patterns": [],
        }
    ]
    response = client.post(
        "/api/v1/shield/analyze-files",
        data={"policies_json": json.dumps(policies)},
        files={
            "files": (
                "numbers.xlsx",
                buf.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["action"] == "block"
    entities = {det["entity"] for det in body["scan_detections"]}
    assert {"FR_NIR", "CREDIT_CARD"}.issubset(entities), entities

    artifact = body["outputs"][0]["artifacts"][0]
    sanitized_bytes = base64.b64decode(artifact["inline_base64"])
    with zipfile.ZipFile(io.BytesIO(sanitized_bytes)) as zf:
        out_sheet = zf.read("xl/worksheets/sheet1.xml").decode("utf-8")
    assert "192129933016862" not in out_sheet
    assert "4532015112830366" not in out_sheet
    assert "1801.80" in out_sheet
    assert "2025" in out_sheet


def test_analyze_docx_redacts_split_runs_and_headers(client: TestClient) -> None:
    buf = io.BytesIO()
    word_ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    document_xml = (
        f'<?xml version="1.0" encoding="UTF-8"?>'
        f'<w:document xmlns:w="{word_ns}"><w:body>'
        "<w:p>"
        "<w:r><w:t>Contact: alice.martin</w:t></w:r>"
        "<w:r><w:t>@acme.fr</w:t></w:r>"
        "</w:p>"
        "<w:p><w:r><w:t>IBAN: FR7630006000011234567890189</w:t></w:r></w:p>"
        "</w:body></w:document>"
    )
    header_xml = (
        f'<?xml version="1.0" encoding="UTF-8"?>'
        f'<w:hdr xmlns:w="{word_ns}">'
        "<w:p><w:r><w:t>NIR: 192129933016862</w:t></w:r></w:p>"
        "</w:hdr>"
    )
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("word/document.xml", document_xml)
        zf.writestr("word/header1.xml", header_xml)

    policies = [
        {
            "id": "sensitive",
            "name": "Sensitive",
            "action": "block",
            "enabled": True,
            "entities": ["EMAIL_ADDRESS", "IBAN_CODE", "FR_NIR"],
            "banned_words": [],
            "regex_patterns": [],
        }
    ]
    response = client.post(
        "/api/v1/shield/analyze-files",
        data={"policies_json": json.dumps(policies)},
        files={
            "files": (
                "contract.docx",
                buf.getvalue(),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["action"] == "block"
    entities = {det["entity"] for det in body["scan_detections"]}
    assert {"EMAIL_ADDRESS", "IBAN_CODE", "FR_NIR"}.issubset(entities), entities

    artifact = body["outputs"][0]["artifacts"][0]
    assert artifact["media_type"] == "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    sanitized_bytes = base64.b64decode(artifact["inline_base64"])
    with zipfile.ZipFile(io.BytesIO(sanitized_bytes)) as zf:
        out_doc = zf.read("word/document.xml").decode("utf-8")
        out_hdr = zf.read("word/header1.xml").decode("utf-8")
    assert "alice.martin@acme.fr" not in out_doc
    assert "alice.martin" not in out_doc
    assert "FR7630006000011234567890189" not in out_doc
    assert "192129933016862" not in out_hdr


def test_analyze_docx_preserves_soft_breaks_and_detects_intl_fr_phone(client: TestClient) -> None:
    from defusedxml import ElementTree as DefusedET

    buf = io.BytesIO()
    word_ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    document_xml = (
        f'<?xml version="1.0" encoding="UTF-8"?>'
        f'<w:document xmlns:w="{word_ns}"><w:body>'
        "<w:p><w:r>"
        "<w:t>Mamadou Adama BARRY</w:t>"
        "<w:br/>"
        "<w:t>+330605999257</w:t>"
        "</w:r></w:p>"
        "</w:body></w:document>"
    )
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("word/document.xml", document_xml)

    policies = [
        {
            "id": "fr-id-card",
            "name": "ID Card",
            "action": "block",
            "enabled": True,
            "entities": ["FR_ID_CARD"],
            "banned_words": [],
            "regex_patterns": [],
        },
        {
            "id": "phone",
            "name": "Phone",
            "action": "sanitize",
            "enabled": True,
            "entities": ["PHONE_NUMBER"],
            "banned_words": [],
            "regex_patterns": [],
        },
    ]
    response = client.post(
        "/api/v1/shield/analyze-files",
        data={"policies_json": json.dumps(policies)},
        files={
            "files": (
                "signature.docx",
                buf.getvalue(),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["action"] == "sanitize"
    entities = {det["entity"] for det in body["scan_detections"]}
    assert "PHONE_NUMBER" in entities, entities
    assert "FR_ID_CARD" not in entities, entities

    artifact = body["outputs"][0]["artifacts"][0]
    sanitized_bytes = base64.b64decode(artifact["inline_base64"])
    with zipfile.ZipFile(io.BytesIO(sanitized_bytes)) as zf:
        out_doc = zf.read("word/document.xml").decode("utf-8")

    assert "+330605999257" not in out_doc
    assert "330605999257" not in out_doc
    assert "FR_ID_CARD" not in out_doc
    assert "+&lt;" not in out_doc
    assert "+<" not in out_doc
    assert "Mamadou Adama BARRY" in out_doc
    assert "&lt;PHONE_NUMBER&gt;" in out_doc

    root = DefusedET.fromstring(out_doc)
    run = root.find(f".//{{{word_ns}}}r")
    assert run is not None
    tags_and_text = [(el.tag.split("}")[-1], el.text) for el in run]
    assert tags_and_text == [
        ("t", "Mamadou Adama BARRY"),
        ("br", None),
        ("t", "<PHONE_NUMBER>"),
    ]


@pytest.mark.parametrize(
    ("filename", "content", "expected_entities"),
    [
        (".env", b"OPENAI_API_KEY=sk-proj-1234567890abcdefghij\n", {"SECRET"}),
        (
            "config.yml",
            b"admin_email: admin@acme.fr\npassword: supersecret123\n",
            {"EMAIL_ADDRESS", "SECRET"},
        ),
        ("script.py", "Clé = 'ghp_123456789012345678901234567890123456' # été\n".encode(), {"SECRET"}),
    ],
)
def test_analyze_config_and_code_files_utf8(
    client: TestClient,
    filename: str,
    content: bytes,
    expected_entities: set[str],
) -> None:
    policies = [
        {
            "id": "secrets-and-email",
            "name": "Secrets & Email",
            "action": "sanitize",
            "enabled": True,
            "entities": ["SECRET", "EMAIL_ADDRESS"],
            "banned_words": [],
            "regex_patterns": [],
        }
    ]
    response = client.post(
        "/api/v1/shield/analyze-files",
        data={"policies_json": json.dumps(policies)},
        files={"files": (filename, content, "application/octet-stream")},
    )
    assert response.status_code == 200, f"{filename}: {response.text}"
    body = response.json()
    assert body["action"] == "sanitize"
    entities = {det["entity"] for det in body["scan_detections"]}
    assert expected_entities.issubset(entities), f"{filename}: {entities}"
    artifact = body["outputs"][0]["artifacts"][0]
    sanitized_text = base64.b64decode(artifact["inline_base64"]).decode("utf-8")
    if filename == "script.py":
        assert "été" in sanitized_text
