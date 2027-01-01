---
name: release-check
description: >-
  Runs full pre-PR, pre-merge, or release verification across the PrivaPrompt
  monorepo (catalogs, agent configs, OpenAPI contract, backend tests/lint/mypy,
  extension builds/zips, Docker Compose, and privacy/manifest audits). Use when
  preparing a release, validating a large PR, or verifying end-to-end health.
---

# Release Check

Execute these checks deterministically and report every result with exact counts/exit status.

## 1. Catalogs & Agent Customizations

```bash
make validate-rules
make validate-agents
```

## 2. OpenAPI Contract Freshness

```bash
cd apps/backend && uv run python scripts/export_openapi.py
git diff --stat apps/backend/openapi.json
```

Confirm unexpected schema diffs are absent (or intentionally committed).

## 3. Backend Suite

```bash
cd apps/backend
uv run pytest
uv run ruff check api core domain/shield/engines tests
uv run mypy api core domain/shield/engines
```

Pass `--no-sync` to `uv run` if running offline. Confirm lazy-ONNX isolation test passes (`onnxruntime` not imported at module load).

## 4. Extension Suite & Multi-Browser Builds

```bash
cd apps/extension
npm test
npm run typecheck
npm run lint
npm run build:chrome
npm run build:edge
npm run build:firefox
```

For tagged releases, also package zips:

```bash
cd apps/extension && npm run zip:chrome && npm run zip:edge && npm run zip:firefox
```

## 5. Docker Compose Configuration

```bash
docker compose config --quiet
ENABLE_ONNX=true docker compose config --quiet
```

## 6. Privacy & Manifest Audit

1. Verify built manifests (`apps/extension/.output/chrome-mv3/manifest.json` and `firefox-mv*/manifest.json`) only request `storage`, `tabs`, `scripting`, and `alarms`.
2. Confirm built `_locales/{en,fr}/messages.json` show `PrivaPrompt` branding with zero outdated terms.
3. Confirm `git status` contains no `.env` files, secrets, or local model weights.
4. Summarize any skipped checks (for example, OCR tests if Tesseract is not installed on the host).
