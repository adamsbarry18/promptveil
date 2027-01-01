---
title: PromptVeil Backend
emoji: 🛡️
colorFrom: indigo
colorTo: cyan
sdk: docker
app_port: 8000
pinned: false
license: mit
short_description: Stateless AI privacy shield API (Presidio, OCR, PDF/DOCX/XLSX)
---

# PromptVeil Backend (Demo Space)

Open-source, stateless **FastAPI** privacy shield backend for the [PromptVeil browser extension](https://github.com/adamsbarry18/promptveil).

> **Demo Disclaimer:** This is a public demo instance intended for **testing with fictional data only**. Do not send real personal, financial, or confidential documents to a public server. For production or real data, run the backend locally (`make docker-up`).

## Capabilities

- **`GET /`** — Service status.
- **`GET /health`** — Engine capabilities (`presidio`, `builtin_detector`, `spacy_models`, `ocr_available`, `onnx_inference`).
- **`POST /api/v1/shield/analyze-prompt`** — Prompt detection & anonymization (SSE streaming supported).
- **`POST /api/v1/shield/analyze-files`** — File analysis & in-place redaction (PDF, DOCX, XLSX, CSV, TXT/code, images with bilingual OCR `fra` + `eng`).

## Connect the PromptVeil Extension

1. Open the **PromptVeil** extension popup.
2. Go to **System → Settings**.
3. Set **Analysis mode** to **Hybrid**.
4. Paste this Space's direct HTTPS URL (e.g. `https://<username>-promptveil-backend.hf.space`) into **Analysis server URL** and click **Test**.

*(Note: Free Hugging Face Spaces sleep after 48 hours of inactivity; the first request may take ~20–30 seconds to wake up.)*

## Optional Contextual AI (ONNX INT8)

By default `ENABLE_ONNX=false` for fast cold starts. To enable free-form name, address, and date detection in a 16 GB RAM Docker Space, add the Space variable **`ENABLE_ONNX=true`** in **Settings → Variables and secrets**.
