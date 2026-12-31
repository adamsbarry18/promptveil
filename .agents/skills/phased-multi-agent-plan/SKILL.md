---
name: phased-multi-agent-plan
description: >-
  Authors multi-agent phased implementation plans (P0/P1/... with implement
  then review loops) under .cursor/phased-plans/. Use when the user asks for a
  phased plan, multi-phase breakdown, or structured implement/review workflow
  executed via @phase-implementer and @phase-reviewer.
---

# Phased Multi-Agent Plan

Author a **phased plan** executed across separate agent chats. The user invokes short slash prompts — agents maintain Done when, Handoff, Progress, and Review findings directly inside the plan file.

## Artifacts

| Artifact | Path | Role |
| --- | --- | --- |
| **Active plan** | `.cursor/phased-plans/<feature>.md` | Writable SSOT (gitignored) |
| **Skeleton** | [references/plan-template.md](references/plan-template.md) | Canonical English template |
| **Hygiene rules** | [references/product-surface.md](references/product-surface.md) | Product vs process boundary |
| **Review checklist** | [references/review-checklist.md](references/review-checklist.md) | 10-point reviewer rubric |
| **Implementer** | `.cursor/agents/phase-implementer.md` | Implements one phase |
| **Reviewer** | `.cursor/agents/phase-reviewer.md` | Reviews one phase |

Never store plans inside `apps/`, `packages/`, or `docs/`.

## Sizing

| Complexity | Phases |
| --- | --- |
| Small | 2–3 sequential |
| Medium | 3–4 |
| Large | 5–7 (optional parallel `PNa` / `PNb` after a shared base) |

## Authoring Rules

1. Start from [references/plan-template.md](references/plan-template.md).
2. Include all required sections: **Usage**, **Principles**, **Quick Start**, **Locked architecture**, **Orchestration**, **Phases** (Goal, Brief, Scope, Out of scope, Files, Done when, Handoff stub), and **Progress**.
3. Define **Out of scope** as explicitly as **Scope**.
4. Enforce product-surface hygiene per [references/product-surface.md](references/product-surface.md) — durable semantic vocabulary only inside `apps/`, `packages/`, and `docs/`.
5. Do not emit walls of copy-paste prompts. End with a short **Usage** block pointing to concrete slash commands:

```markdown
## Usage

Active plan: `.cursor/phased-plans/<feature>.md`

Order: P0 → review → P1 → review → …

New chat each time (agents update the plan themselves):

/phase-implementer P0 <feature>.md
/phase-reviewer P0 <feature>.md

/phase-implementer P1 <feature>.md
/phase-reviewer P1 <feature>.md

Ask before commit/PR after each implement. Each agent ends with `### Next chat`
and the exact next slash command.
```

Print the same Usage block in chat so the user can start immediately.

## Anti-Patterns

- Dumping huge copy-paste prompt walls
- Asking the user to fill Handoff or Progress
- Combining multiple phases into one big-bang PR
- Leaking phase IDs, ticket shorthand, or `.cursor/phased-plans/` links into product files
- Relaxing quality gates, thresholds, or privacy invariants just to pass a check
