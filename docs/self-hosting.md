# Self-Hosting Guide

PromptVeil ships as a simple 2-app monorepo (`apps/extension` + `apps/backend`). Pick the mode that fits your machine:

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
