from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.main import create_app
from core import span_detector_client
from core.span_detector_client import (
    BuiltinSpanDetector,
    InProcessOnnxSpanDetector,
    build_span_detector,
)
from domain.shield.engines.privacy_filter.types import RawDetectedSpan

_BACKEND_ROOT = Path(__file__).resolve().parents[1]


class _FakeOnnxEngine:
    model_name = "openai/privacy-filter"
    model_revision = "7ffa9a043d54d1be"

    def detect(
        self,
        texts: list[str],
        labels: list[str],
        threshold: float,
    ) -> list[list[RawDetectedSpan]]:
        _ = threshold
        rows: list[list[RawDetectedSpan]] = []
        for text in texts:
            spans: list[RawDetectedSpan] = []
            if "Alice" in text and "private_person" in labels:
                idx = text.index("Alice")
                spans.append(RawDetectedSpan(start=idx, end=idx + 5, label="private_person", score=0.98))
            rows.append(spans)
        return rows

    def close(self) -> None:
        return None


def test_build_span_detector_returns_builtin_when_onnx_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(span_detector_client.settings, "enable_onnx", False)
    detector = build_span_detector()
    assert isinstance(detector, BuiltinSpanDetector)
    assert detector.health().model_name == "builtin-rules"
    spans = detector.detect(["Email me at alice@example.com"], 0.5)
    assert len(spans[0]) == 1
    assert spans[0][0].label == "EMAIL_ADDRESS"


def test_build_span_detector_falls_back_when_onnx_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(span_detector_client.settings, "enable_onnx", True)
    detector = build_span_detector()
    assert isinstance(detector, BuiltinSpanDetector)


def test_inprocess_onnx_detector_maps_labels_and_exposes_health() -> None:
    detector = InProcessOnnxSpanDetector(_FakeOnnxEngine())
    assert detector.health().model_name == "openai/privacy-filter"
    rows = detector.detect(["Hello Alice"], 0.5)
    assert len(rows[0]) == 1
    assert rows[0][0].label == "PERSON"

    app = create_app(span_detector=detector, warmup=False)
    with TestClient(app) as client:
        health = client.get("/health").json()
        assert health["engine"]["onnx_inference"] is True
        assert health["engine"]["onnx_model"] == "openai/privacy-filter@7ffa9a04"

        res = client.post(
            "/api/v1/shield/analyze-prompt",
            json={
                "prompt": "Hello Alice!",
                "policies": [
                    {
                        "id": "p-person",
                        "name": "Person Names",
                        "action": "sanitize",
                        "severity": "medium",
                        "data_category": "pii",
                        "enabled": True,
                        "entities": ["PERSON"],
                        "banned_words": [],
                        "regex_patterns": [],
                    }
                ],
            },
        )
        assert res.status_code == 200
        body = res.json()
        assert body["engine_mode"] == "presidio+onnx"
        assert body["action"] == "sanitize"
        assert "Alice" not in (body["sanitized_prompt"] or "")


def test_engines_package_import_does_not_load_onnxruntime() -> None:
    completed = subprocess.run(
        [
            sys.executable,
            "-c",
            "import domain.shield.engines, sys\n"
            "assert 'onnxruntime' not in sys.modules\n"
            "assert 'domain.shield.engines.privacy_filter.engine' not in sys.modules\n",
        ],
        cwd=_BACKEND_ROOT,
        env={**os.environ, "PYTHONPATH": str(_BACKEND_ROOT)},
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
