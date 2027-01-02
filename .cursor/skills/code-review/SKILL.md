---
name: code-review
description: >-
  Reviews code changes for correctness, regressions, privacy/security risks,
  and test coverage using a severity-first output. Use when reviewing pull
  requests, diffs, commits, or when the user asks for a code review or audit.
---

# Code Review

## When to Use

- The user asks for a review, code audit, PR review, or bug/risk check.
- A set of commits, diffs, or changed files needs merge-readiness validation.

Do not use this skill for plain summaries of changes or direct implementation requests.

## Context Gathering

1. Inspect the full diff (`git diff`, `git diff --cached`, or `git diff <base>...<head>`).
2. Read every modified file in full so surrounding logic and call sites are clear.
3. Grep for callers, importers, types, and tests of changed symbols.
4. Read existing tests covering the touched area before reporting coverage gaps.
5. Check impact on `pyproject.toml`, `package.json`, `wxt.config.ts`, `openapi.json`, `docker-compose.yml`, and `packages/provider-rules/*.json`.

## Risk-Tier Scoping (PrivaPrompt)

When a diff exceeds ~15 files or ~500 changed lines, triage and review tier-by-tier:

- **Tier 1 (in depth):**
  - Privacy & data leakage (no raw prompts, file contents, filenames, or secret values logged/stored).
  - Extension interceptor nonce authentication and `window.postMessage` origin checks.
  - Browser manifest permissions (must stay limited to `storage`, `tabs`, `scripting`, `alarms`).
  - Detection/redaction accuracy, false positives, and ReDoS / bounded regex timeouts.
  - Backend API/SSE contracts (`/api/v1/shield/*`), error handling, and lazy ONNX isolation.
- **Tier 2 (carefully):**
  - Hybrid orchestrator, circuit breaker, PDF/XLSX/OCR pipelines, config loaders.
- **Tier 3 (scan):**
  - Vue UI components, Tailwind styling, docs, generated files.

State explicitly if any Tier 3 files were only scanned.

## Review Workflow

1. Check high-risk areas first: correctness, regressions, privacy exposure, concurrency, failure modes, and SSOT drift (`provider-rules` ↔ `src/data`, `.agents/skills` ↔ `.cursor/skills`, `openapi.json`).
2. Validate tests cover modified behavior, edge cases, and negative/false-positive paths.
3. Order findings highest severity first with concrete evidence, impact, and minimal fix.
4. Close with residual gaps and open questions.

## Severity Rubric

- **Critical:** Secret/raw-data leak, security vulnerability, data loss, or major outage risk.
- **High:** Definite functional bug or regression in a core prompt/file protection flow.
- **Medium:** Reliability, performance, false-positive/false-negative, or maintainability issue.
- **Low:** Minor improvement or optional cleanup.

## Merge Recommendation

- **Block:** Any Critical or High finding exists.
- **Approve with comments:** Only Medium or Low findings.
- **Approve:** No findings, or only Low-severity items.

## Output Format

```markdown
## Change Summary

- 1–3 concise, factual bullets

## Highlights

- Notable good patterns or solid tests (omit if none)

## Findings

- [Critical|High|Medium|Low] Short title - `path/to/file:line`
  - Evidence: what in the diff demonstrates the issue
  - Impact: user or system impact
  - Fix: minimal corrective action

(If none: "No issues found.")

## Recommendation

Block | Approve with comments | Approve

## Test Gaps

- Missing assertions, negative paths, or manual browser checks (omit if adequate)

## Review Scope

- Files reviewed in depth: N
- Files scanned: N (omit if all reviewed in depth)
```

## Guardrails

- Prioritize real defects and privacy risks over stylistic preferences.
- Never invent issues; report "No issues found." when clean.
- Cite exact file paths, line numbers, and symbols.
- Keep fixes minimal and aligned with existing PrivaPrompt conventions.
