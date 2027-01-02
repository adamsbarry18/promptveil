# Self-Hosting Guide

PrivaPrompt ships as a simple 2-app monorepo (`apps/extension` + `apps/backend`). Pick the mode that fits your machine:

## Mode 1: Extension Only (Zero Server)

Instant prompt protection against emails, payment cards, IBANs, French NIR, passports, IP addresses, API keys/secrets, labeled account numbers/birth dates, contextual names/addresses, and custom rules.

```bash
cd apps/extension
npm install
npm run build:chrome   # or build:edge / build:firefox
```

Load `.output/chrome-mv3/` as an unpacked extension in Chrome/Edge (or `.output/firefox-mv2/` in Firefox).

## Mode 2: Hybrid Unified Backend (Docker - Recommended)

Starts **one single container** containing FastAPI, Presidio, `BuiltinSpanDetector`, `libmagic`, Poppler, and Tesseract OCR (`eng` + `fra`).

```bash
# Optional: customize backend runtime settings (or pass BACKEND_PORT=8080 make docker-up)
cp apps/backend/.env.example apps/backend/.env
make docker-up
```

Verify:

```bash
curl http://localhost:8000/health
```

Expected capabilities: `presidio: true`, `builtin_detector: true`, `ocr_available: true`, `onnx_inference: false`.

## Mode 3: Hybrid Unified Backend + In-Process ONNX INT8

Uses the **exact same single container**, with `ENABLE_ONNX=true`. First boot downloads the pinned ONNX Privacy Filter weights (~1.5 GB) into the persistent `hf_cache` volume and loads them once inside the single async worker.

```bash
make docker-up-onnx
```

Verify:

```bash
curl http://localhost:8000/health
```

Expected capabilities: `presidio: true`, `onnx_inference: true`, `ocr_available: true`.

## Mode 4: Local Python Development (`uv`)

```bash
make setup
make dev-backend       # http://localhost:8000

# Optional in-process ONNX:
make setup-onnx
ENABLE_ONNX=true uv run --directory apps/backend python scripts/download_models.py
ENABLE_ONNX=true make dev-backend
```

## Mode 5: Free Cloud Demo on Hugging Face Spaces (Gradio SDK + FastAPI, 0 €)

Ideal for sharing a **free public demo URL** so testers can try PDF/DOCX/XLSX/OCR analysis without running Docker locally (no credit card required — Hugging Face's Docker SDK requires a paid plan, so this template uses the **free Gradio SDK** with FastAPI mounted alongside it).

> **Important:** Use public demo instances with **fictional test data only**. Keep `http://localhost:8000` as the default in the extension.

1. Create a new Space on <https://huggingface.co/new-space>:
   - **SDK:** `Gradio` (`Blank` template — free)
   - **Hardware:** `CPU Basic` (free; or default free tier if `CPU Basic` is locked)
   - **Visibility:** `Public`
2. Clone your Space repo and copy `apps/backend` plus the Hugging Face template files:
   ```bash
   git clone https://huggingface.co/spaces/<YOUR_HF_USERNAME>/privaprompt-backend /tmp/hf-privaprompt
   cp -r apps/backend/. /tmp/hf-privaprompt/
   cp deploy/huggingface/README.md deploy/huggingface/packages.txt deploy/huggingface/requirements.txt deploy/huggingface/app.py /tmp/hf-privaprompt/
   cd /tmp/hf-privaprompt
   rm -rf .venv .env .pytest_cache .mypy_cache .ruff_cache Dockerfile *.egg-info tests
   find . -name '__pycache__' -exec rm -rf {} +
   git add .
   git commit -m "feat: deploy PrivaPrompt backend"
   git push
   ```
3. Once built, verify `https://<YOUR_HF_USERNAME>-privaprompt-backend.hf.space/health`.
4. Testers can paste that HTTPS URL in the extension popup under **System → Settings → Analysis server URL**.
5. *(Optional)* To enable contextual AI detection (ONNX INT8), uncomment the ONNX packages in `requirements.txt` and set the Space variable `ENABLE_ONNX=true` under **Settings → Variables and secrets**.
