# PrivaPrompt - Agent Instructions

PrivaPrompt is an open-source (MIT), local-first, stateless AI privacy shield protecting prompts and files sent to generative AI services (ChatGPT, Claude, Mistral Le Chat).

## Repository Layout

- `apps/backend/` - Single-process, stateless FastAPI backend (Presidio + `BuiltinSpanDetector` + optional in-process ONNX INT8 Privacy Filter + PDF/XLSX/CSV/TXT/OCR file redaction via SSE).
- `apps/extension/` - Browser extension for Chrome, Edge, and Firefox (WXT + Vue 3 + TypeScript + Tailwind v4 + pure-TS local DLP engine + 4-tab popup).
- `packages/provider-rules/` - Declarative JSON catalogs and schemas for supported AI providers and policy presets.
- `scripts/` - Validation and sync scripts (`validate_rules.py`, `sync_provider_rules.py`, `sync_agent_skills.py`).
- `docs/` - Durable repository-wide documentation.

## Non-Negotiable Product Invariants

1. **No SaaS, no auth, no database, no web dashboard** - All configuration lives inside the 4-tab extension popup.
2. **Zero raw data persistence or logging** - Never log or persist raw prompts, uploaded file bytes/contents, original filenames, or matched secret values. History stores metadata only.
3. **Canonical naming** - Brand is `PrivaPrompt`; domain term is `shield` (`/api/v1/shield/*`, `domain/shield/`, `ShieldAnalysisResponse`, French UI `Bouclier`).
4. **Minimal browser permissions** - Keep extension permissions strictly limited to `storage`, `tabs`, `scripting`, and `alarms`.
5. **Single-process backend with lazy optional ONNX** - `ENABLE_ONNX=false` is the default. Never import `onnxruntime`, `tokenizers`, or `huggingface_hub` at module top level.
6. **Clean product surface** - Keep working plans, phase IDs, and ticket shorthand out of `apps/`, `packages/`, and `docs/`.

## Single Sources of Truth (SSOT)

| Artifact | SSOT Path | Sync / Regenerate Command | Target |
| --- | --- | --- | --- |
| AI providers & policy presets | `packages/provider-rules/*.json` | `make sync-rules` | `apps/extension/src/data/*.json` |
| Agent skills | `.agents/skills/` | `make sync-agents` | `.cursor/skills/` |
| OpenAPI contract | `apps/backend/api/` | `cd apps/backend && uv run python scripts/export_openapi.py` | `apps/backend/openapi.json` |

## Common Commands

```bash
make test              # Run backend pytest + extension Vitest
make lint              # Run ruff + mypy + eslint + vue-tsc
make validate-rules    # Validate JSON schemas and provider catalog sync
make validate-agents   # Validate AGENTS.md, .agents/skills, .cursor/*, and mirror parity
make build-ext-chrome  # Build MV3 extension for Chrome (also :edge, :firefox)
docker compose config --quiet
```

## Agent Customization Map

- Shared skills (SSOT): `.agents/skills/` (synced to `.cursor/skills/`).
- Modular Cursor rules: `.cursor/rules/*.mdc`.
- Cursor multi-phase subagents: `.cursor/agents/` (`phase-implementer.md`, `phase-reviewer.md`).
- Local working plans (gitignored): `.cursor/phased-plans/<feature>.md`.
- Area-specific instructions: `apps/backend/AGENTS.md`, `apps/extension/AGENTS.md`.
