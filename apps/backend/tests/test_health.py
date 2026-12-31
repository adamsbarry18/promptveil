from __future__ import annotations

from fastapi.testclient import TestClient


def test_health_reports_capabilities(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["engine"]["presidio"] is True
    assert body["engine"]["onnx_inference"] is False
    assert isinstance(body["engine"]["ocr_available"], bool)


def test_catalog_entities_lists_expected_types(client: TestClient) -> None:
    response = client.get("/api/v1/catalog/entities")
    assert response.status_code == 200
    entities = response.json()["entities"]
    assert isinstance(entities, list)
    assert "EMAIL_ADDRESS" in entities
    assert "CREDIT_CARD" in entities
    assert "IBAN_CODE" in entities
    assert "SECRET" in entities
    assert "FR_NIR" in entities


def test_cors_allows_extension_origin(client: TestClient) -> None:
    response = client.options(
        "/api/v1/shield/analyze-prompt",
        headers={
            "Origin": "chrome-extension://abcdefghijklmnop",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert response.status_code in {200, 204}
    assert response.headers.get("access-control-allow-origin") == "*"
