# Phased Plans (Local Scratch)

Active multi-agent plans live at `.cursor/phased-plans/<feature>.md` and are **gitignored** (except this `README.md`).

- Author a plan using the `phased-multi-agent-plan` skill (`.agents/skills/phased-multi-agent-plan/SKILL.md`).
- Canonical skeleton: `.agents/skills/phased-multi-agent-plan/references/plan-template.md`.
- Keep working phase IDs and process notes here — never inside `apps/`, `packages/`, or `docs/`.

## Running a Phase

Open a new chat per step:

```text
/phase-implementer P0 <feature>.md
/phase-reviewer P0 <feature>.md
```

Each agent updates Done when, Handoff, Progress, and Review findings directly in the plan and ends with the exact next-chat slash command.
