from __future__ import annotations

import shutil
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.routes.shield.routes import router as shield_router
from api.routes.shield.schemas import EngineCapabilities, HealthStatusResponse
from core.config.runtime import warm_all_promoted
from core.logger import get_logger
from core.settings import settings
from core.span_detector_client import build_span_detector
from domain.shield.config import get_shield_bundle, init_shield_runtime, served_entities
from domain.shield.core.process_capacity import validate_inter_process_capacity_dir
from domain.shield.processing.scanner_pool import get_scanner_pool
from domain.shield.scanners.entity_resources import spacy_models_ready
from domain.shield.scanners.span_detector import SpanDetector

logger = get_logger("privaprompt.api")
APP_VERSION = "0.1.0"


def _warmup_scanners_async() -> None:
    try:
        get_scanner_pool().warmup()
        logger.info("shield.scanner_pool.warmup_complete")
    except Exception as exc:
        logger.warning("shield.scanner_pool.warmup_skipped: %s", exc)


def create_app(*, span_detector: SpanDetector | None = None, warmup: bool = True) -> FastAPI:
    """Create the stateless PrivaPrompt FastAPI application (no auth required)."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        warm_all_promoted()
        bundle = init_shield_runtime()
        validate_inter_process_capacity_dir(
            configured_dir=bundle.concurrency.capacity_dir,
            logger=logger,
        )

        detector = span_detector if span_detector is not None else build_span_detector()
        is_onnx = bool(getattr(detector, "is_enabled", False))
        onnx_model: str | None = None
        if is_onnx:
            try:
                health = detector.health()
                onnx_model = f"{health.model_name}@{health.model_revision[:8]}"
            except Exception as exc:
                logger.warning("ONNX health check failed during startup: %s", exc)
                is_onnx = False

        get_scanner_pool().configure_detector(detector)
        app.state.onnx_enabled = is_onnx
        app.state.onnx_model = onnx_model
        app.state.ocr_available = shutil.which("tesseract") is not None
        app.state.spacy_models = spacy_models_ready()

        if warmup:
            threading.Thread(
                target=_warmup_scanners_async,
                name="privaprompt-scanner-warmup",
                daemon=True,
            ).start()

        logger.info(
            "PrivaPrompt API ready (onnx=%s, ocr=%s, entities=%d)",
            app.state.onnx_enabled,
            app.state.ocr_available,
            len(served_entities(bundle)),
        )
        try:
            yield
        finally:
            get_scanner_pool().close_detector()

    app = FastAPI(
        title="PrivaPrompt Shield API",
        description="Open-source stateless AI privacy shield (MIT, no auth).",
        version=APP_VERSION,
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.parsed_cors_origins,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(shield_router, prefix="/api/v1/shield", tags=["shield"])

    @app.get("/", tags=["system"])
    def root() -> dict[str, str]:
        return {
            "service": "PrivaPrompt Shield API",
            "status": "ok",
            "version": APP_VERSION,
            "health": "/health",
        }

    @app.get("/health", response_model=HealthStatusResponse, tags=["system"])
    def health() -> HealthStatusResponse:
        return HealthStatusResponse(
            status="ok",
            version=APP_VERSION,
            engine=EngineCapabilities(
                presidio=True,
                builtin_detector=True,
                spacy_models=bool(getattr(app.state, "spacy_models", False)),
                onnx_inference=bool(getattr(app.state, "onnx_enabled", False)),
                onnx_model=getattr(app.state, "onnx_model", None),
                ocr_available=bool(getattr(app.state, "ocr_available", False)),
            ),
        )

    @app.get("/api/v1/catalog/entities", tags=["catalog"])
    def list_entities() -> dict[str, list[str]]:
        bundle = get_shield_bundle()
        return {"entities": sorted(served_entities(bundle))}

    return app


app = create_app()
