# PrivaPrompt

**Open-source, local-first AI privacy shield for Chrome, Edge, and Firefox.**

PrivaPrompt protects users from accidentally leaking sensitive data (PII, API keys, credentials, IBANs, government IDs, confidential documents) when chatting with generative AI tools such as **ChatGPT**, **Claude**, **Gemini**, **Grok**, **Perplexity**, **DeepSeek**, and **Mistral Le Chat**.

- **Simple 2-app monorepo**: just `apps/extension` + `apps/backend` (no separate inference microservice, no web dashboard, no auth, no SaaS).
- **Zero SaaS, zero accounts, zero tracking** - MIT licensed, stateless, privacy-first.
- **Everything in the extension popup** - manage rules, AI providers, hybrid/local mode, theme, language, and metadata-only activity directly from the popup.
- **Hybrid engine**:
  - **Local mode (instant, zero server)**: built-in TypeScript DLP engine runs directly in your browser in `< 5 ms`.
  - **Hybrid / FastAPI mode (default `http://localhost:8000`)**: single unified FastAPI container adding Presidio NER, **file analysis & redaction** (PDF, DOCX, XLSX/CSV, TXT/MD/JSON, PNG/JPEG/WEBP OCR) with SSE streaming, and **optional in-process ONNX INT8 Privacy Filter** (`ENABLE_ONNX=true`) for contextual detection of free-form names, addresses, and dates. Auto-falls back gracefully when unavailable.

## Try It / Live Demo

### 1. Download the Browser Extension (`v1.0.1`)

Grab the latest pre-built bundle from [**GitHub Releases (`v1.0.1`)**](https://github.com/adamsbarry18/privaprompt/releases/latest):

- **Chrome**: `privaprompt-extension-1.0.1-chrome.zip` (unzip → `chrome://extensions` → Developer mode → *Load unpacked*)
- **Edge**: `privaprompt-extension-1.0.1-edge.zip` (unzip → `edge://extensions` → Developer mode → *Load unpacked*)
- **Firefox**: `privaprompt-extension-1.0.1-firefox.zip` (`about:debugging` → *This Firefox* → *Load Temporary Add-on*)

Prompt protection works immediately out of the box in **Local mode** — no server required.

### 2. Run the Analysis Backend Locally (1 Command, GHCR)

To enable **PDF / DOCX / XLSX / OCR** file analysis and Presidio on your own machine:

```bash
docker run -p 8000:8000 ghcr.io/adamsbarry18/privaprompt/backend:latest
```

### 3. Optional Public Demo Server *(Fictional Data Only)*

Want to test file & OCR redaction without running Docker? Paste this URL into **PrivaPrompt → System → Settings → Analysis server URL** and click **Test**:

- **Demo URL**: `https://adams21-privaprompt-backend.hf.space` ([health check](https://adams21-privaprompt-backend.hf.space/health))

> **Privacy note:** Free Spaces sleep after inactivity (first request takes ~20–30 s to wake up). Never send real personal, financial, or confidential documents to a public demo server — use fictional test files or self-host locally.

### Screenshots

| Prompt Protection | File & OCR Redaction |
| :---: | :---: |
| ![Prompt protection modal](docs/assets/store/01-prompt-protection-modal.png) | ![File and OCR redaction modal](docs/assets/store/02-file-redaction-modal.png) |
| **Shield Popup** | **Detection Rules** |
| ![Shield popup](docs/assets/store/03-popup-shield.png) | ![Rules popup](docs/assets/store/04-popup-rules.png) |
| **7+ AI Platforms** | **Metadata-Only Activity** |
| ![Providers popup](docs/assets/store/05-popup-providers.png) | ![Activity popup](docs/assets/store/06-popup-activity.png) |

## Monorepo Layout

```text
privaprompt/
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

Then open the PrivaPrompt popup → **Shield** / **Settings** → verify `http://localhost:8000` shows **Connected** (and live `Presidio` / `ONNX` / `OCR` badges).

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
- **Repository**: [github.com/adamsbarry18/privaprompt](https://github.com/adamsbarry18/privaprompt)
- **Contributors**: See [GitHub Contributors](https://github.com/adamsbarry18/privaprompt/graphs/contributors) and [CONTRIBUTING.md](CONTRIBUTING.md)

## License

MIT - see [LICENSE](LICENSE).
