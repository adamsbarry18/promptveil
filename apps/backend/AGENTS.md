# Backend (`apps/backend`) - Agent Instructions

Stateless, authentication-free, single-process FastAPI backend for PrivaPrompt.

## Architecture Map

- `api/main.py` - App factory, lifespan warmup, health/capabilities endpoints, router mounting (`/api/v1/shield/*`, `/api/v1/catalog/entities`).
- `api/routes/shield/` - Request parsing, policy evaluation, SSE streaming, schemas, error mapping.
- `core/` - `settings.py`, `span_detector_client.py` (`BuiltinSpanDetector` + `InProcessOnnxSpanDetector`), `cancellation.py`, `config/` (lifecycle, registry, types).
- `domain/shield/` - Core analysis engine:
  - `scanners/` - Presidio entity scanner, `_BlankSpacyNlpEngine` fallback (`entity_resources.py`), regex/substring scanners, guards (`entity_guards.py`).
  - `engines/privacy_filter/` - Optional in-process ONNX INT8 Privacy Filter (batching, Viterbi decoding, snapshot loader).
  - `sources/` - File extractors and redactors (`pdf_*`, `xlsx_*`, `image_*`, `text_file_source.py`).
  - `artifacts/` - Inline base64 delivery contract and PDF transport.
  - `processing/` - Analysis orchestration, chunking, JSON preprocessing, scanner pool.
  - `contract/entity-catalog.yml` - Canonical entity IDs and eval groups.
- `configs/runtime/` - `base/shield.yml` (allowlist, chunking, regex timeouts, concurrency) and `seeds/shield.calibration.yml` (thresholds).

## Key Invariants

- **No spaCy model download required** - `entity_resources.py` falls back to `_BlankSpacyNlpEngine` when `en_core_web_sm` / `fr_core_news_sm` are absent. Do not break zero-download startup.
- **Lazy optional ONNX** - Keep `onnxruntime`, `tokenizers`, and `huggingface_hub` strictly inside functions/methods and under `[project.optional-dependencies].onnx` in `pyproject.toml`. Default runtime (`ENABLE_ONNX=false`) must work with `BuiltinSpanDetector`.
- **File & OCR redaction fidelity** - Preserve synthetic `\n` line breaks in `pdf_rect_redaction.py`, keep inline base64 artifact delivery, and respect configured regex match timeouts and concurrency limits.
- **Privacy & logging** - Never log raw prompt text, file bytes, filenames, or detected secret values. Only emit structured counts, categories, timings, and status codes.
- **Contract sync** - When API routes or schemas change, regenerate `openapi.json`.

## Verification Commands

```bash
cd apps/backend
uv run pytest
uv run ruff check api core domain/shield/engines tests
uv run mypy api core domain/shield/engines
uv run python scripts/export_openapi.py
```

In offline/sandboxed environments where `uv` cannot reach PyPI, pass `--no-sync` (`uv run --no-sync pytest`).
