# Plan Template (Phased Multi-Agent)

Copy this structure into **`.cursor/phased-plans/<feature>.md`**. Agents populate Handoff, Review findings, and Progress during execution — leave stubs only when authoring.

```markdown
# <Feature> — Multi-Agent Plan

Execution plan for <goal>. One agent = one phase = one PR.

## Usage

Active plan: `.cursor/phased-plans/<feature>.md`

Order: P0 → review → P1 → review → …

New chat each time (agents update Handoff / Progress):

/phase-implementer P0 <feature>.md
/phase-reviewer P0 <feature>.md

/phase-implementer P1 <feature>.md
/phase-reviewer P1 <feature>.md

Ask before commit/PR after each implement.

## Principles (all agents)

| Principle | Application |
| --- | --- |
| **Zero raw-data leakage** | Never log or persist raw prompts, file contents, filenames, or secret values. |
| **Clean product surface** | Product paths (`apps/`, `packages/`, `docs/`) hold durable vocabulary and current state only. Process notes stay in this plan. |
| **Docs = current state** | No migration diaries or phase chronology in durable docs. |
| **Strong typing** | Strict TypeScript (`vue-tsc`) and typed Python (`mypy`). |
| **Single source of truth** | Sync `packages/provider-rules/` and `.agents/skills/` via scripts; never fork copies manually. |
| **Quality bars** | Do not relax detection thresholds, timeouts, permissions, or tests just to pass a check. |

## Quick Start (for agents)

1. Read Locked architecture + only the assigned phase.
2. Out of scope is a hard stop.
3. Finish = Done when + verification commands + update Handoff + Progress.

```bash
# Run only the checks relevant to touched paths
make validate-rules
make validate-agents
cd apps/backend && uv run pytest && uv run ruff check api core domain/shield/engines tests && uv run mypy api core domain/shield/engines
cd apps/extension && npm test && npm run typecheck && npm run lint
```

---

## Locked architecture (do not renegotiate)

### Contracts
- … (canonical durable names only)

### Global out of scope
- …
- Do not modify unrelated plans under `.cursor/phased-plans/`.

---

## Orchestration

| Rule | Detail |
| --- | --- |
| 1 agent = 1 phase = 1 PR | |
| Order | P0 → P1 → … |

```mermaid
flowchart LR
  P0[P0] --> P1[P1]
```

---

## Phase P0 — <title>

**Goal.** …

**Agent brief.** …

### Scope
- …

### Out of scope
- …

### Files
- …

### Done when
- [ ] …

### Handoff

```text
PR: (ask user before commit/PR)
Commands run:
  …
Quality gates:
  … # → passed | n/a docs-only
Follow-ups P1: …
```

---

## Progress

| Phase | Status | PR | Notes |
| --- | --- | --- | --- |
| P0 … | Pending | — | |
```
