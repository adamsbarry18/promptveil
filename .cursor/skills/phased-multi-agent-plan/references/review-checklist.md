# Phase Review Checklist

Used by `@phase-reviewer`. Record **Pass / Fail** + `path:line` evidence for each item.

See [product-surface.md](product-surface.md) for boundary rules.

1. **Goal / Done when** accomplished for this phase.
2. **Principles respected** (privacy/no raw-data logging, typing, KISS/DRY, canonical `shield` vocabulary).
3. **No unapproved fallback / dual path / legacy alias.**
4. **Product surface clean** - no phase IDs, ticket shorthand, migration diaries, or `.cursor/phased-plans/` links leaked into `apps/`, `packages/`, or `docs/`.
5. **Errors & edge cases** handled (including ReDoS bounds, boundary punctuation, missing optional deps).
6. **Code ↔ plan alignment** (docs updated only if Scope listed them).
7. **Concise code & comments** (no noisy or obsolete commentary).
8. **Out of scope untouched.**
9. **Quality bars preserved** (thresholds, minimal browser permissions, lazy ONNX isolation, test assertions not weakened).
10. **Quality gates verified** - Handoff records green commands for every touched area (`make validate-rules`, `make validate-agents`, backend `pytest`/`ruff`/`mypy`, extension `npm test`/`typecheck`/`lint`). Skip only for docs/plan-only diffs.

## Verdict & Persistence (Mandatory)

- **Approve:** Done when met; no blocking Fail on items 1–4 or 8–10; checks green. Propose one commit message matching repo style (`feat:`/`fix:`/`chore:`). Do **not** commit unless asked.
- **Request changes:** Persist prioritized, actionable fixes under `### Review findings` and update the **Progress** row inside `.cursor/phased-plans/<feature>.md`. Never leave findings only in chat.
