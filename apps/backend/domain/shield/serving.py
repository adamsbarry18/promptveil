"""Process-wide contextual span detector wiring."""

from __future__ import annotations

from core.logger import get_logger
from domain.shield.processing.scanner_pool import get_scanner_pool
from domain.shield.scanners.span_detector import SpanDetector

_logger = get_logger("shield.serving")


def init_span_detector(detector: SpanDetector) -> None:
    """Log remote detector identity and inject it into ``ScannerPool``."""
    health = detector.health()
    _logger.info(
        "span_detector.ready model=%s revision=%s",
        health.model_name,
        health.model_revision,
    )
    get_scanner_pool().configure_detector(detector)
