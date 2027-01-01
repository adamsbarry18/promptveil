"""Hugging Face Spaces (ZeroGPU / Gradio) entrypoint for the PrivaPrompt FastAPI backend."""

from __future__ import annotations

try:
    import spaces  # type: ignore[import-not-found]
except ImportError:
    spaces = None

import os
import shutil
import sys
import threading
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent
CACHE_ROOT = Path("/tmp/privaprompt")  # nosec B108 - ephemeral writable dir on HF Spaces
NLTK_DIR = CACHE_ROOT / "nltk_data"
SPACY_DIR = CACHE_ROOT / "spacy"
HF_DIR = CACHE_ROOT / "huggingface"

for directory in (NLTK_DIR, SPACY_DIR, HF_DIR / "hub"):
    directory.mkdir(parents=True, exist_ok=True)

os.environ.setdefault("NLTK_DATA", str(NLTK_DIR))
os.environ.setdefault("SPACY_MODEL_DIR", str(SPACY_DIR))
os.environ.setdefault("HF_HOME", str(HF_DIR))
os.environ.setdefault("HF_HUB_CACHE", str(HF_DIR / "hub"))
os.environ.setdefault("HUGGINGFACE_HUB_CACHE", str(HF_DIR / "hub"))
os.environ.setdefault("ENABLE_ONNX", "false")
os.environ["GRADIO_SSR_MODE"] = "False"

for path in (str(BASE_DIR), str(SPACY_DIR)):
    if path not in sys.path:
        sys.path.insert(0, path)

# Download NLTK tokenizers, spaCy FR/EN models, and (optionally) ONNX weights into /tmp/privaprompt.
from scripts.download_models import main as download_models  # noqa: E402

download_models()

import gradio as gr  # noqa: E402
from fastapi import APIRouter  # noqa: E402

from api.main import APP_VERSION, _warmup_scanners_async  # noqa: E402
from api.routes.shield.routes import router as shield_router  # noqa: E402
from api.routes.shield.schemas import EngineCapabilities, HealthStatusResponse  # noqa: E402
from core.config.runtime import warm_all_promoted  # noqa: E402
from core.logger import get_logger  # noqa: E402
from core.span_detector_client import build_span_detector  # noqa: E402
from domain.shield.config import get_shield_bundle, init_shield_runtime, served_entities  # noqa: E402
from domain.shield.core.process_capacity import validate_inter_process_capacity_dir  # noqa: E402
from domain.shield.processing.scanner_pool import get_scanner_pool  # noqa: E402
from domain.shield.scanners.entity_resources import spacy_models_ready  # noqa: E402

logger = get_logger("privaprompt.hf")
SPACE_URL_HINT = "https://<username>-privaprompt-backend.hf.space"


def _init_shield_state(app_state: Any) -> None:
    warm_all_promoted()
    bundle = init_shield_runtime()
    validate_inter_process_capacity_dir(
        configured_dir=bundle.concurrency.capacity_dir,
        logger=logger,
    )

    detector = build_span_detector()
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
    app_state.onnx_enabled = is_onnx
    app_state.onnx_model = onnx_model
    app_state.ocr_available = shutil.which("tesseract") is not None
    app_state.spacy_models = spacy_models_ready()

    threading.Thread(
        target=_warmup_scanners_async,
        name="privaprompt-scanner-warmup",
        daemon=True,
    ).start()

    logger.info(
        "PrivaPrompt API ready (onnx=%s, ocr=%s, entities=%d)",
        app_state.onnx_enabled,
        app_state.ocr_available,
        len(served_entities(bundle)),
    )


def _attach_privaprompt_routes(gradio_app: Any) -> None:
    router = APIRouter()

    @router.get("/health", response_model=HealthStatusResponse, tags=["system"])
    def health() -> HealthStatusResponse:
        return HealthStatusResponse(
            status="ok",
            version=APP_VERSION,
            engine=EngineCapabilities(
                presidio=True,
                builtin_detector=True,
                spacy_models=bool(getattr(gradio_app.state, "spacy_models", False)),
                onnx_inference=bool(getattr(gradio_app.state, "onnx_enabled", False)),
                onnx_model=getattr(gradio_app.state, "onnx_model", None),
                ocr_available=bool(getattr(gradio_app.state, "ocr_available", False)),
            ),
        )

    @router.get("/api/v1/catalog/entities", tags=["catalog"])
    def list_entities() -> dict[str, list[str]]:
        bundle = get_shield_bundle()
        return {"entities": sorted(served_entities(bundle))}

    router.include_router(shield_router, prefix="/api/v1/shield", tags=["shield"])

    # Prepend custom API routes so they take precedence over Gradio's catch-all routes.
    prepended = list(router.routes)
    gradio_app.router.routes[0:0] = prepended
    logger.info(
        "Mounted PrivaPrompt routes: %s",
        sorted({getattr(route, "path", "") for route in prepended if getattr(route, "path", "")}),
    )


def _status_ping() -> str:
    return f"PrivaPrompt Backend v{APP_VERSION} is running."


if spaces is not None:
    _status_ping = spaces.GPU(duration=10)(_status_ping)

with gr.Blocks(title="PrivaPrompt Backend") as demo:
    gr.Markdown(
        f"""
        # PrivaPrompt Backend (`v{APP_VERSION}`)

        Stateless open-source **FastAPI** privacy shield API running on Hugging Face Spaces (**MIT License**).

        > **Demo Disclaimer:** Use this public demo with **fictional test data only**.
        > Never send real personal, financial, or confidential documents to a public server.
        > For real documents, self-host locally with `make docker-up`.

        ### API Endpoints
        - `GET /health` — Engine capabilities (`presidio`, `spacy_models`, `ocr_available`, `onnx_inference`)
        - `POST /api/v1/shield/analyze-prompt` — Prompt detection & anonymization (SSE streaming)
        - `POST /api/v1/shield/analyze-files` — PDF / DOCX / XLSX / CSV / TXT / Image OCR redaction
        - `GET /api/v1/catalog/entities` — Supported entity catalog

        ### Connect the PrivaPrompt Browser Extension
        1. Open the **PrivaPrompt** popup → **System → Settings**.
        2. Set **Analysis mode** to **Hybrid**.
        3. Paste this Space's direct URL (`{SPACE_URL_HINT}`) into **Analysis server URL** and click **Test**.
        """
    )
    status_btn = gr.Button("Check status")
    status_out = gr.Textbox(label="Status", interactive=False)
    status_btn.click(fn=_status_ping, outputs=status_out)

if __name__ == "__main__":
    # Let Gradio/ZeroGPU manage server binding natively with SSR disabled so FastAPI
    # routes (/health, /api/v1/shield/*) return JSON directly without Node SSR interception.
    gradio_app, _, _ = demo.launch(
        server_name="0.0.0.0",  # nosec B104
        prevent_thread_lock=True,
        ssr_mode=False,
    )
    _init_shield_state(gradio_app.state)
    _attach_privaprompt_routes(gradio_app)
    demo.block_thread()
