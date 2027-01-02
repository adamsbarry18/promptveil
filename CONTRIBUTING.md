# Contributing to PrivaPrompt

Thank you for contributing to [**PrivaPrompt**](https://github.com/adamsbarry18/privaprompt)!

## Development Setup

Prerequisites:
- Python 3.12+ and [uv](https://docs.astral.sh/uv/)
- Node.js >= 24 and npm >= 11
- Optional: Docker Desktop & Tesseract OCR (`eng` + `fra`)

```bash
make          # one-command bootstrap (.env, deps, sync, pv-* shortcuts)
make check    # validate catalogs, agents, lint, security, and tests
```

## Adding a New AI Provider

1. Edit `packages/provider-rules/providers.json` following `packages/provider-rules/schema/provider.schema.json`.
2. Add the provider's domains and `requestConfigs` (`urlPattern`, `promptPath`, optional `fileUploadPath`).
3. Run `make validate-rules` and verify prompt/file interception in Chrome/Edge/Firefox.
4. Keep `apps/extension/src/data/` synced when updating provider rules (or run the sync step).
5. Open a pull request describing the provider endpoint structure (never include personal tokens or private URLs).

## Code Standards

- **Python (`apps/backend`)**: `ruff`, `mypy`, `pytest` (type annotations required on API/core/engines code).
- **Extension (`apps/extension`)**: strict TypeScript, ESLint, Prettier, `vue-tsc`, Vitest.
- **Privacy rule**: Never log raw prompts, uploaded file contents, or matched secret values anywhere.

## Maintainer & Contributors

- **Author & Maintainer**: [Adams (`@adamsbarry18`)](https://github.com/adamsbarry18)
- **Contributors**: See [GitHub Contributors](https://github.com/adamsbarry18/privaprompt/graphs/contributors)
