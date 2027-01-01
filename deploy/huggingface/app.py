"""Hugging Face Spaces entrypoint mounting PromptVeil FastAPI with the free Gradio SDK."""

from __future__ import annotations

import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
CACHE_ROOT = Path("/tmp/promptveil")  # nosec B108 - ephemeral writable dir on HF Spaces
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

for path in (str(BASE_DIR), str(SPACY_DIR)):
    if path not in sys.path:
        sys.path.insert(0, path)

# Download NLTK tokenizers, spaCy FR/EN models, and (optionally) ONNX weights into /tmp/promptveil.
from scripts.download_models import main as download_models  # noqa: E402

download_models()

import gradio as gr  # noqa: E402
import uvicorn  # noqa: E402

from api.main import APP_VERSION, create_app  # noqa: E402

fastapi_app = create_app()
# Remove FastAPI's JSON GET / route so Gradio owns the landing page at /.
fastapi_app.router.routes = [
    route for route in fastapi_app.router.routes if getattr(route, "path", None) != "/"
]

SPACE_URL_HINT = "https://<username>-promptveil-backend.hf.space"

with gr.Blocks(title="PromptVeil Backend") as demo:
    gr.Markdown(
        f"""
        # PromptVeil Backend (`v{APP_VERSION}`)

        Stateless open-source **FastAPI** privacy shield API running on Hugging Face Spaces (**MIT License**).

        > **Demo Disclaimer:** Use this public demo with **fictional test data only**.
        > Never send real personal, financial, or confidential documents to a public server.
        > For real documents, self-host locally with `make docker-up`.

        ### API Endpoints
        - `GET /health` — Engine capabilities (`presidio`, `spacy_models`, `ocr_available`, `onnx_inference`)
        - `POST /api/v1/shield/analyze-prompt` — Prompt detection & anonymization (SSE streaming)
        - `POST /api/v1/shield/analyze-files` — PDF / DOCX / XLSX / CSV / TXT / Image OCR redaction
        - `GET /api/v1/catalog/entities` — Supported entity catalog

        ### Connect the PromptVeil Browser Extension
        1. Open the **PromptVeil** popup → **System → Settings**.
        2. Set **Analysis mode** to **Hybrid**.
        3. Paste this Space's direct URL (`{SPACE_URL_HINT}`) into **Analysis server URL** and click **Test**.
        """
    )

app = gr.mount_gradio_app(fastapi_app, demo, path="/")

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "7860"))
    uvicorn.run(app, host="0.0.0.0", port=port)  # nosec B104 - required by HF Spaces
