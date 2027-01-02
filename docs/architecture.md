# PrivaPrompt Architecture

PrivaPrompt is a streamlined **2-app, open-source, stateless, hybrid AI privacy shield** with zero SaaS dependency, zero authentication, and zero raw data persistence.

## High-Level Flow

```mermaid
flowchart LR
    U[User Browser] --> P[AI Web App\nChatGPT / Claude / Gemini / Grok / Perplexity / DeepSeek / Le Chat]
    subgraph EXT["apps/extension (WXT + Vue 3 + TS)"]
      I[Page Context\nRequestInterceptor.ts] <-->|"postMessage + nonce"| C[Content Script\nFileUploadHandler + Shadow DOM]
      C <--> B[Background Worker\nHybrid Orchestrator]
      B --> L[Local DLP Engine\nRegex + Luhn/IBAN/NIR < 5ms]
      B --> S[(browser.storage.local\nRules, Providers, Metadata)]
    end
    I --> P
    B -->|"SSE Stream (optional)"| API["apps/backend\nUnified FastAPI Process"]
    subgraph API_BOX["Single Async Worker (No Duplicate Model RAM)"]
      API --> PR[Presidio + BuiltinSpanDetector +\nPDF/XLSX/OCR Redactors]
      API -.->|"ENABLE_ONNX=true (in-process)"| ONNX[PrivacyFilterEngine\nONNX INT8 + DynamicBatcher + Viterbi]
    end
```

## Components

### 1. Browser Extension (`apps/extension`)
- **Page Interceptor (`src/interceptor/`)**: strict TypeScript `fetch` and `XMLHttpRequest` hooks injected with a one-time cryptographic nonce (`data-pv-nonce`), supporting JSON and `form_json` payloads.
- **Content Script (`src/content/`)**: nonce-verified messaging, `change`/`drop`/`paste` file upload interception with `DataTransfer` replay, and lazy-mounted Shadow DOM overlays (`ProgressPill.vue`, `PolicyModal.vue`).
- **Background Service Worker (`src/background/`)**: routes requests through `hybrid-orchestrator.ts` with a `CircuitBreaker`, SSE streaming client, and metadata-only activity recorder.
- **Built-in Local DLP Engine (`src/local-engine/`)**: zero-dependency TypeScript detectors with checksum validation (Luhn, ISO-7064 mod-97, French INSEE key), secrets, custom banned words/regex, and consistent placeholder anonymization.
- **All-in-one 4-tab Popup (`src/components/popup/`)**: Shield, Rules, Providers, and Activity/Settings.

### 2. Unified FastAPI Backend (`apps/backend`)
- Runs as a **single async worker** (`uvicorn api.main:app`), so the optional ONNX model (~1.5 GB) is loaded **only once in RAM** - no separate inference container or internal HTTP hop required.
- Zero database, zero login, zero cookies (`allow_credentials=False`).
- Evaluates client-provided `policies[]` with strict precedence: `block > sanitize > alert > allow`.
- Analyzes and redacts **prompts** and **files** (PDF, XLSX, CSV, TXT/MD/JSON, PNG/JPEG/WEBP OCR) via native async SSE streaming.
- **In-process ONNX engine (`domain/shield/engines/privacy_filter/`)**: lazy-loaded only when `ENABLE_ONNX=true`. Falls back seamlessly to `BuiltinSpanDetector` if disabled, optional dependencies are missing, or model weights are not cached.

### 3. Shared Catalog (`packages/provider-rules`)
- Declarative JSON single source of truth for AI providers and policy presets, validated by `scripts/validate_rules.py` and synced via `scripts/sync_provider_rules.py`.
