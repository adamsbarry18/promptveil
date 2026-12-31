# Extension (`apps/extension`) - Agent Instructions

Cross-browser extension (Chrome MV3, Edge MV3, Firefox) built with WXT, Vue 3, TypeScript, and Tailwind CSS v4.

## Architecture Map

- `src/local-engine/` - Pure TypeScript, zero-dependency DLP engine (`detectors.ts`, `validators.ts`, `engine.ts`).
- `src/interceptor/` - MAIN-world strict-TS fetch/XHR interceptor bundled separately via `vite.interceptor.config.ts` into `public/request-interceptor.js`.
- `src/background/` - Service worker / background orchestrator (`hybrid-orchestrator.ts`, `streaming-client.ts`, `sse-parser.ts`, `artifact-resolver.ts`, `message-router.ts`).
- `src/content/` - Content script handlers (`network-analyzer.ts`, `file-upload-handler.ts`, `provider-matcher.ts`, `ui-manager.ts`).
- `src/components/` - `popup/` (4-tab UI), `overlay/` (`PolicyModal.vue`, `ProgressPill.vue`, `DetectionList.vue`), `ui/` (`Pv*` primitives).
- `src/storage/` - Local browser storage wrappers (settings, policies, providers, metadata-only history).
- `src/locales/` - Browser extension manifests (`en.json`, `fr.json`) and popup/overlay strings (`app/en.json`, `app/fr.json`).
- `src/data/` - Synced copies of `packages/provider-rules/*.json`. **Never hand-edit these files.**

## Key Invariants

- **Strict TypeScript & Vue 3** - Use `<script setup lang="ts">`, avoid `any`, keep `vue-tsc -b --noEmit` and ESLint clean.
- **Shadow DOM CSS isolation** - Keep Tailwind v4 `:host` resets in `src/assets/css/main.css` (built to `public/shadow-dom.css` via `npm run build:css`) and keep `sourcemap: !isDevelopment` in `wxt.config.ts`.
- **Nonce-authenticated interceptor bridge** - All `window.postMessage` traffic between MAIN world and content script must validate the session nonce. In `src/interceptor/prompt.ts`, numeric `promptPath` segments must traverse both object keys (e.g. `"0"`) and array indices.
- **EN/FR i18n parity** - Every key added to `src/locales/en.json` or `src/locales/app/en.json` must have a matching key in `fr.json` (verified by `tests/i18n-locales.test.ts`).
- **Minimal manifest permissions** - Only `storage`, `tabs`, `scripting`, and `alarms`. Do not add identity, cookie, or broad telemetry permissions.
- **Privacy** - `src/storage/history.ts` records metadata only (never raw prompts, filenames, or secret values).

## Verification Commands

```bash
cd apps/extension
npm test
npm run typecheck
npm run lint
npm run build:chrome
npm run build:edge
npm run build:firefox
```
