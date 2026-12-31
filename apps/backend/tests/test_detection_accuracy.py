"""End-to-end sensitive-data detection accuracy & false-positive matrix (FR/EN)."""

from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any

import fitz
import pytest
from fastapi.testclient import TestClient

_PRESETS_PATH = Path(__file__).resolve().parents[3] / "packages" / "provider-rules" / "policy-presets.json"


def _load_all_enabled_policies() -> list[dict[str, Any]]:
    raw = json.loads(_PRESETS_PATH.read_text(encoding="utf-8"))
    return [
        {
            "id": p["id"],
            "name": p["name"],
            "action": p["action"],
            "severity": p["severity"],
            "data_category": p["dataCategory"],
            "enabled": True,
            "entities": p["entities"],
            "banned_words": p["bannedWords"],
            "regex_patterns": p["regexPatterns"],
            "applied_languages": p.get("appliedLanguages"),
        }
        for p in raw
    ]


POSITIVE_CASES = [
    (
        "email",
        "Contactez moi sur jean.dupont@entreprise.fr pour le devis.",
        "EMAIL_ADDRESS",
        "jean.dupont@entreprise.fr",
        "sanitize",
    ),
    ("phone_fr", "Appelle-moi au 06 12 34 56 78 demain.", "PHONE_NUMBER", "06 12 34 56 78", "sanitize"),
    (
        "phone_intl",
        "Call our desk at +33 1 42 86 82 00 anytime.",
        "PHONE_NUMBER",
        "+33 1 42 86 82 00",
        "sanitize",
    ),
    (
        "phone_fr_intl_leading_zero",
        "Téléphone : +330605999257",
        "PHONE_NUMBER",
        "+330605999257",
        "sanitize",
    ),
    (
        "phone_fr_intl_paren_zero",
        "Téléphone : +33 (0)6 05 99 92 57",
        "PHONE_NUMBER",
        "+33 (0)6 05 99 92 57",
        "sanitize",
    ),
    (
        "iban_fr",
        "Voici mon IBAN: FR76 3000 6000 0112 3456 7890 189 merci.",
        "IBAN_CODE",
        "FR76 3000 6000 0112 3456 7890 189",
        "block",
    ),
    (
        "credit_card",
        "Ma carte Visa est 4532 0151 1283 0366 expire 12/28.",
        "CREDIT_CARD",
        "4532 0151 1283 0366",
        "block",
    ),
    ("fr_nir_spaced", "Numéro de sécu: 1 85 01 75 123 456 09", "FR_NIR", "1 85 01 75 123 456 09", "block"),
    ("fr_nir_compact", "NIR: 185017512345609", "FR_NIR", "185017512345609", "block"),
    ("fr_passport", "Mon passeport français est 12AB34567.", "FR_PASSPORT", "12AB34567", "block"),
    ("aws_key", "AWS_ACCESS_KEY_ID=AKIAIOSFODNN7EXAMPLE", "SECRET", "AKIAIOSFODNN7EXAMPLE", "block"),
    (
        "openai_key",
        "Ma clé OpenAI est sk-proj-abc1234567890XYZabcdef123456",
        "SECRET",
        "sk-proj-abc1234567890XYZabcdef123456",
        "block",
    ),
    (
        "github_token",
        "Token GitHub: ghp_1234567890abcdefghijklmnopqrstuvwxyz",
        "SECRET",
        "ghp_1234567890abcdefghijklmnopqrstuvwxyz",
        "block",
    ),
    (
        "gitlab_token",
        "GitLab: glpat-1234567890abcdef123456",
        "SECRET",
        "glpat-1234567890abcdef123456",
        "block",
    ),
    (
        "slack_token",
        "Slack bot: xoxb-1234567890-abcdef-secret",
        "SECRET",
        "xoxb-1234567890-abcdef-secret",
        "block",
    ),
    (
        "jwt",
        "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U",
        "SECRET",
        "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9",
        "block",
    ),
    ("pem", "-----BEGIN RSA PRIVATE KEY-----\nMIIEpA...", "SECRET", "BEGIN RSA PRIVATE KEY", "block"),
    ("password_kv", 'Mon mot de passe: password="Sup3rS3cret!2026"', "SECRET", "Sup3rS3cret!2026", "block"),
    ("ip_v4", "Le serveur interne tourne sur 192.168.1.42.", "IP_ADDRESS", "192.168.1.42", "sanitize"),
    (
        "private_url",
        "Admin panel: https://admin:s3cr3t@intranet.local/panel",
        "URL",
        "intranet.local",
        "alert",
    ),
    ("account_num", "Compte client: ACC-987654321", "ACCOUNT_NUMBER", "ACC-987654321", "sanitize"),
    ("dob_fr", "Date de naissance: 14/07/1990", "DATE_TIME", "14/07/1990", "alert"),
    ("person_fr", "Je m'appelle Jean Dupont et je travaille à Lyon.", "PERSON", "Jean Dupont", "sanitize"),
    ("location_fr", "J'habite au 14 Rue de la Paix, Paris.", "LOCATION", "14 Rue de la Paix", "sanitize"),
]


@pytest.mark.parametrize("case_id,prompt,expected_entity,sensitive_fragment,expected_action", POSITIVE_CASES)
def test_backend_detects_and_handles_sensitive_data(
    client: TestClient,
    case_id: str,
    prompt: str,
    expected_entity: str,
    sensitive_fragment: str,
    expected_action: str,
) -> None:
    policies = _load_all_enabled_policies()
    response = client.post(
        "/api/v1/shield/analyze-prompt",
        json={"prompt": prompt, "policies": policies},
    )
    assert response.status_code == 200, f"{case_id} returned {response.status_code}: {response.text}"
    body = response.json()
    entities = {det["entity"] for det in body["scan_detections"]}
    assert expected_entity in entities, (
        f"{case_id}: expected {expected_entity}, got {entities} ({body['scan_detections']})"
    )
    assert body["action"] == expected_action, (
        f"{case_id}: expected action={expected_action}, got {body['action']}"
    )

    if expected_action in {"sanitize", "block"}:
        assert body["sanitized_prompt"] is not None
        assert sensitive_fragment not in body["sanitized_prompt"], (
            f"{case_id}: sensitive value leaked in sanitized_prompt={body['sanitized_prompt']!r}"
        )


NEGATIVE_CASES = [
    ("clean_fr", "Peux-tu m'expliquer la différence entre HTTP/2 et HTTP/3 ?"),
    ("clean_en", "Write a Python function to reverse a linked list in O(n) time."),
    ("version_nums", "Release v1.2.3 deployed with 4096 tokens on port 8000."),
    ("invalid_luhn", "Test invalid card 4532 0151 1283 0367 should not trigger."),
    ("invalid_iban", "Bad IBAN FR76 3000 6000 0112 3456 7890 180 should not trigger."),
    ("invalid_nir", "Bad NIR 1 85 01 75 123 456 99 should not trigger."),
]


@pytest.mark.parametrize("case_id,prompt", NEGATIVE_CASES)
def test_backend_avoids_false_positives(client: TestClient, case_id: str, prompt: str) -> None:
    policies = _load_all_enabled_policies()
    response = client.post(
        "/api/v1/shield/analyze-prompt",
        json={"prompt": prompt, "policies": policies},
    )
    assert response.status_code == 200, f"{case_id}: {response.text}"
    body = response.json()
    assert body["action"] == "allow", f"{case_id}: unexpected detections={body['scan_detections']}"
    assert body["scan_detections"] == [], f"{case_id}: unexpected detections={body['scan_detections']}"


def test_backend_pdf_redacts_real_presets_without_custom_words(client: TestClient) -> None:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Client email: alice.martin@acme.fr", fontsize=12)
    page.insert_text((72, 96), "IBAN: FR76 3000 6000 0112 3456 7890 189", fontsize=12)
    page.insert_text((72, 120), "AWS key: AKIAIOSFODNN7EXAMPLE", fontsize=12)
    pdf_bytes = doc.tobytes()
    doc.close()

    policies = _load_all_enabled_policies()
    response = client.post(
        "/api/v1/shield/analyze-files",
        data={"policies_json": json.dumps(policies)},
        files={"files": ("sensitive.pdf", pdf_bytes, "application/pdf")},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["action"] == "block"
    entities = {det["entity"] for det in body["scan_detections"]}
    assert {"EMAIL_ADDRESS", "IBAN_CODE", "SECRET"}.issubset(entities), entities

    artifact = body["outputs"][0]["artifacts"][0]
    redacted_bytes = base64.b64decode(artifact["inline_base64"])
    out_doc = fitz.open(stream=redacted_bytes, filetype="pdf")
    try:
        extracted = "\n".join(p.get_text() for p in out_doc)
    finally:
        out_doc.close()

    assert "alice.martin@acme.fr" not in extracted
    assert "FR76 3000 6000 0112 3456 7890 189" not in extracted
    assert "AKIAIOSFODNN7EXAMPLE" not in extracted


def test_backend_detects_payslip_fr_nir_and_comma_addresses(client: TestClient) -> None:
    policies = _load_all_enabled_policies()
    prompt = (
        "11, rue de l'académie\n"
        "3 Rue Lucie Berger\n"
        "N° de sécurité sociale : 192129933016862"
    )
    response = client.post(
        "/api/v1/shield/analyze-prompt",
        json={"prompt": prompt, "policies": policies},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["action"] == "block"
    entities = {det["entity"] for det in body["scan_detections"]}
    assert "FR_NIR" in entities
    assert "LOCATION" in entities
    locations = [
        prompt[det["start"] : det["end"]]
        for det in body["scan_detections"]
        if det["entity"] == "LOCATION"
    ]
    assert any("11, rue" in loc.lower() for loc in locations)
    assert any("3 rue lucie berger" in loc.lower() for loc in locations)


def test_backend_intl_fr_phone_not_misclassified_as_fr_id_card(client: TestClient) -> None:
    policies = _load_all_enabled_policies()
    response = client.post(
        "/api/v1/shield/analyze-prompt",
        json={"prompt": "Téléphone : +330605999257", "policies": policies},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    entities = {det["entity"] for det in body["scan_detections"]}
    assert "PHONE_NUMBER" in entities, body["scan_detections"]
    assert "FR_ID_CARD" not in entities, body["scan_detections"]
    assert body["action"] == "sanitize"
    assert body["sanitized_prompt"] == "Téléphone : <PHONE_NUMBER>"


def test_ocr_word_boxes_preserve_line_breaks_and_offsets() -> None:
    from domain.shield.sources.image_ocr_source import build_word_boxes_from_ocr_result

    ocr_result = {
        "text": ["11,", "rue", "Alpha", "192129933016862"],
        "left": [10, 40, 80, 10],
        "top": [10, 10, 10, 40],
        "width": [25, 30, 50, 140],
        "height": [12, 12, 12, 12],
        "conf": [90, 92, 91, 95],
        "block_num": [1, 1, 1, 2],
        "par_num": [1, 1, 1, 1],
        "line_num": [1, 1, 1, 1],
    }
    ocr_text, boxes = build_word_boxes_from_ocr_result(ocr_result)
    assert ocr_text == "11, rue Alpha\n192129933016862"
    for box in boxes:
        assert ocr_text[box.start : box.end] == box.text


def test_default_tesseract_languages_prefer_fra_and_eng(monkeypatch: pytest.MonkeyPatch) -> None:
    from domain.shield.sources import image_file_source

    monkeypatch.setattr(
        image_file_source,
        "_available_tesseract_languages",
        lambda: frozenset({"eng", "fra", "osd"}),
    )
    assert image_file_source._resolve_tesseract_languages(None) == ["fra", "eng"]
    assert image_file_source._resolve_tesseract_languages([]) == ["fra", "eng"]
    assert image_file_source._resolve_tesseract_languages(["en"]) == ["eng"]
