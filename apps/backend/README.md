# PrivaPrompt Backend (Unified FastAPI)

Single-process, stateless, authentication-free AI privacy shield API supporting:
- **Prompt analysis & anonymization** (Presidio + `BuiltinSpanDetector` + Regex + Substring)
- **Optional in-process ONNX Runtime INT8 Privacy Filter** (`ENABLE_ONNX=true`, dynamic batching + constrained Viterbi decoding)
- **File analysis & redaction** (PDF, XLSX, CSV, TXT/MD/JSON, PNG/JPEG/WEBP OCR)
- **Real-time SSE progress streaming**
- **Graceful fallback**: automatically uses `BuiltinSpanDetector` if `ENABLE_ONNX=false`, optional packages aren't installed, or weights aren't cached

## Quick Start

```bash
cp .env.example .env   # optional runtime overrides
uv sync --group dev
uv run uvicorn api.main:app --host 127.0.0.1 --port 8000 --reload
```

To enable contextual ONNX detection locally:

```bash
uv sync --group dev --extra onnx
ENABLE_ONNX=true uv run python scripts/download_models.py
ENABLE_ONNX=true uv run uvicorn api.main:app --host 0.0.0.0 --port 8000
```

## Endpoints

- `GET /health`
- `GET /api/v1/catalog/entities`
- `POST /api/v1/shield/analyze-prompt`
- `POST /api/v1/shield/analyze-prompt/stream`
- `POST /api/v1/shield/analyze-files`
- `POST /api/v1/shield/analyze-files/stream`

## Tests & Quality

```bash
uv run pytest
uv run ruff check api core domain/shield/engines tests
uv run mypy api core domain/shield/engines
```
