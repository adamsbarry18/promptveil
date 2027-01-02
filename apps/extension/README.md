# PrivaPrompt Browser Extension

Cross-browser extension (Chrome MV3, Edge MV3, Firefox) built with **WXT**, **Vue 3**, **TypeScript**, and **Tailwind CSS v4**.

## Features

- **All-in-one 4-tab popup**: Shield (quick controls & counters), Rules (presets + custom banned words/regex), Providers (ChatGPT, Claude, Mistral Le Chat + custom), and Activity/Settings (metadata-only log, hybrid engine mode, FastAPI URL, Dark/Light theme, EN/FR language, export/import).
- **Hybrid protection**:
  - Instant built-in local DLP engine (Email, Credit Card Luhn, IBAN mod-97, FR NIR, Phone, IP, Secrets, custom words & regex).
  - Optional connection to the local FastAPI backend (`http://localhost:8000`) for Presidio NER, optional ONNX Privacy Filter, and **file analysis & redaction** (PDF, XLSX, CSV, TXT, PNG/JPEG/WEBP OCR) via SSE streaming.
- **Privacy-first overlays**: Shadow DOM floating progress pill and interactive sanitize/block modal with nonce-authenticated page messaging.

## Development

Prerequisites: Node.js >= 24 and npm >= 11.

```bash
npm install
npm run dev          # Chrome
npm run dev:edge     # Edge
npm run dev:firefox  # Firefox
```

## Build & Test

```bash
npm test
npm run typecheck
npm run lint
npm run build:chrome
npm run build:edge
npm run build:firefox
```
