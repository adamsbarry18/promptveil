# PromptVeil

**Open-source, local-first AI privacy shield for Chrome, Edge, and Firefox.**

PromptVeil protects users from accidentally leaking sensitive data (PII, API keys, credentials, IBANs, government IDs, confidential documents) when chatting with generative AI tools such as **ChatGPT**, **Claude**, **Gemini**, **Grok**, **Perplexity**, **DeepSeek**, and **Mistral Le Chat**.

- **Simple 2-app monorepo**: just `apps/extension` + `apps/backend` (no separate inference microservice, no web dashboard, no auth, no SaaS).
- **Zero SaaS, zero accounts, zero tracking** - MIT licensed, stateless, privacy-first.
- **Everything in the extension popup** - manage rules, AI providers, hybrid/local mode, theme, language, and metadata-only activity directly from the popup.
- **Hybrid engine**:
  - **Local mode (instant, zero server)**: built-in TypeScript DLP engine runs directly in your browser in `< 5 ms`.
  - **Hybrid / FastAPI mode (default `http://localhost:8000`)**: single unified FastAPI container adding Presidio NER, **file analysis & redaction** (PDF, XLSX/CSV, TXT/MD/JSON, PNG/JPEG/WEBP OCR) with SSE streaming, and **optional in-process ONNX INT8 Privacy Filter** (`ENABLE_ONNX=true`) for contextual detection of free-form names, addresses, and dates. Auto-falls back gracefully when unavailable.

## Monorepo Layout

```text
promptveil/
├── apps/
│   ├── backend/        # Unified stateless FastAPI API (Presidio + Builtin + optional in-process ONNX + Files OCR + SSE)
│   └── extension/      # WXT + Vue 3 + TypeScript + Tailwind v4 browser extension (Chrome, Edge, Firefox)
├── packages/
│   └── provider-rules/ # Declarative JSON catalogs (providers + policy presets) with JSON Schemas
├── docs/               # Architecture, self-hosting, and provider contribution guides
├── scripts/            # Validation and catalog sync scripts
├── docker-compose.yml  # One-command self-host (ENABLE_ONNX=false|true)
└── Makefile            # Unified dev/test/build commands
```

## Quick Start

### 0. One-Command Bootstrap (`make`)

Run `make` alone from the repository root to idempotently create `apps/backend/.env`, install backend and extension dependencies, sync provider catalogs and agent skills, and register `pv-*` shell shortcuts (`pv-back`, `pv-up`, `pv-build`, `pv-test`, `pv-check`, ...):

```bash
make          # same as: make setup
make help     # list all available commands
make check    # validate catalogs, agents, lint, security, and tests
```

### 1. Browser Extension Only (Local Mode)

Requires Node.js >= 24 and npm >= 11.

```bash
cd apps/extension
npm install
npm run dev          # Chrome with hot-reload
npm run dev:edge     # Edge
npm run dev:firefox  # Firefox
```

Build distributable bundles:

```bash
make build-ext-chrome
make build-ext-edge
make build-ext-firefox
```

### 2. Hybrid Mode with Unified FastAPI Backend

**Fast default (Presidio + BuiltinSpanDetector + Files OCR):**

```bash
make docker-up
```

**With in-process ONNX INT8 Privacy Filter enabled:**

```bash
make docker-up-onnx
```

Then open the PromptVeil popup → **Shield** / **Settings** → verify `http://localhost:8000` shows **Connected** (and live `Presidio` / `ONNX` / `OCR` badges).

### 3. Local Python Development

```bash
make setup
make dev-backend      # http://localhost:8000
# Optional ONNX extras:
make setup-onnx && ENABLE_ONNX=true make dev-backend
```

## Documentation

- [Architecture](docs/architecture.md) - unified 2-app hybrid design, nonce messaging, and privacy guarantees
- [Self-Hosting Guide](docs/self-hosting.md) - extension-only, Docker, Docker + ONNX, local dev, and free Hugging Face Spaces demo
- [Adding an AI Provider](docs/add-provider.md) - declarative provider rules and validation
- [Privacy Policy](PRIVACY.md) - store-ready privacy policy and permissions justification
- [Security Policy](SECURITY.md) - threat model and vulnerability reporting

## Author & Contributors

- **Author & Maintainer**: [Adams (`@adamsbarry18`)](https://github.com/adamsbarry18)
- **Repository**: [github.com/adamsbarry18/promptveil](https://github.com/adamsbarry18/promptveil)
- **Contributors**: See [GitHub Contributors](https://github.com/adamsbarry18/promptveil/graphs/contributors) and [CONTRIBUTING.md](CONTRIBUTING.md)

## License

MIT - see [LICENSE](LICENSE).
