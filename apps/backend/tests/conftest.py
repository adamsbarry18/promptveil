from __future__ import annotations

from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient

from api.main import create_app
from core.span_detector_client import BuiltinSpanDetector


@pytest.fixture
def client() -> Generator[TestClient, None, None]:
    app = create_app(span_detector=BuiltinSpanDetector(), warmup=False)
    with TestClient(app) as test_client:
        yield test_client
