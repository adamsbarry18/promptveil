from __future__ import annotations

import base64
import io
import json
import zipfile

import fitz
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
