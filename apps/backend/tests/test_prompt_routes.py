from __future__ import annotations

from fastapi.testclient import TestClient


def test_analyze_prompt_detects_banned_word_and_regex(client: TestClient) -> None:
    response = client.post(
        "/api/v1/shield/analyze-prompt",
        json={
            "prompt": "My project codename is ProjectApollo and ticket is PRV-12345.",
            "policies": [
                {
                    "id": "custom-words",
                    "name": "Internal Codenames",
                    "action": "sanitize",
                    "severity": "high",
                    "data_category": "business_information",
                    "enabled": True,
                    "entities": [],
                    "banned_words": ["ProjectApollo"],
                    "regex_patterns": [r"PRV-\d{5}"],
                }
            ],
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["action"] == "sanitize"
    assert len(body["scan_detections"]) >= 1
    assert body["sanitized_prompt"] is not None
    assert "ProjectApollo" not in body["sanitized_prompt"]
    assert "PRV-12345" not in body["sanitized_prompt"]
    assert body["engine_mode"] == "presidio"


def test_analyze_prompt_clean_returns_allow(client: TestClient) -> None:
    response = client.post(
        "/api/v1/shield/analyze-prompt",
        json={
            "prompt": "What is the capital of France?",
            "policies": [
                {
                    "id": "custom-words",
                    "name": "Internal Codenames",
                    "action": "block",
                    "enabled": True,
                    "entities": [],
                    "banned_words": ["ProjectApollo"],
                    "regex_patterns": [],
                }
            ],
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["action"] == "allow"
    assert body["scan_detections"] == []


def test_analyze_prompt_requires_policies_or_scan_profile(client: TestClient) -> None:
    response = client.post("/api/v1/shield/analyze-prompt", json={"prompt": "Hello"})
    assert response.status_code == 400


def test_analyze_prompt_stream_emits_sse_events(client: TestClient) -> None:
    with client.stream(
        "POST",
        "/api/v1/shield/analyze-prompt/stream",
        json={
            "prompt": "Please review SECRET_TOKEN_XYZ.",
            "policies": [
                {
                    "id": "custom-secret",
                    "name": "Custom Secret",
                    "action": "block",
                    "enabled": True,
                    "entities": [],
                    "banned_words": ["SECRET_TOKEN_XYZ"],
                    "regex_patterns": [],
                }
            ],
        },
    ) as response:
        assert response.status_code == 200
        assert "text/event-stream" in response.headers.get("content-type", "")
        text = "".join(response.iter_text())
        assert "event: result" in text
        assert "event: done" in text
        assert '"action": "block"' in text or '"action":"block"' in text
