---
title: PrivaPrompt Backend
emoji: 🛡️
colorFrom: indigo
colorTo: blue
sdk: gradio
python_version: "3.12"
app_file: app.py
pinned: false
license: mit
short_description: Stateless AI privacy shield API (Presidio, OCR, PDF/DOCX)
---

# PrivaPrompt Backend (Demo Space)

Open-source, stateless **FastAPI** privacy shield backend for the [PrivaPrompt browser extension](https://github.com/adamsbarry18/privaprompt), hosted on the free Hugging Face **Gradio** SDK with the full FastAPI API mounted directly alongside it.

> **Demo Disclaimer:** This is a public demo instance intended for **testing with fictional data only**. Do not send real personal, financial, or confidential documents to a public server. For production or real data, run the backend locally (`make docker-up`).

## API Endpoints

- **`GET /health`** — Engine capabilities (`presidio`, `builtin_detector`, `spacy_models`, `ocr_available`, `onnx_inference`).
- **`POST /api/v1/shield/analyze-prompt`** — Prompt detection & anonymization (SSE streaming supported).
- **`POST /api/v1/shield/analyze-files`** — File analysis & in-place redaction (PDF, DOCX, XLSX, CSV, TXT/code, images with bilingual OCR `fra` + `eng`).
- **`GET /api/v1/catalog/entities`** — Supported entity list.

## Connect the PrivaPrompt Extension

1. Open the **PrivaPrompt** extension popup.
2. Go to **System → Settings**.
3. Set **Analysis mode** to **Hybrid**.
4. Paste this Space's direct HTTPS URL (e.g. `https://adams21-privaprompt-backend.hf.space`) into **Analysis server URL** and click **Test**.

*(Note: Free Hugging Face Spaces sleep after inactivity; the first request may take ~20–30 seconds to wake up.)*

## Optional Contextual AI (ONNX INT8)

By default `ENABLE_ONNX=false` for fast cold starts. To enable free-form name, address, and date detection, uncomment the ONNX dependencies in `requirements.txt` and add the Space variable **`ENABLE_ONNX=true`** in **Settings → Variables and secrets**.
