# Agent Customizations (`.agents/`)

This directory is the **single source of truth (SSOT)** for PrivaPrompt's reusable AI Agent Skills, compatible with the Agent Skills open standard (Antigravity, Cursor, and other supporting agents).

## Structure

- `skills/<name>/SKILL.md` - On-demand multi-step workflows (progressive disclosure).
- `skills/<name>/references/` - Supporting checklists and templates loaded only when needed.

## Cross-Tool Architecture

| Tool / Standard | Location | Role |
| --- | --- | --- |
| Universal rules | `AGENTS.md`, `apps/*/AGENTS.md` | Always-on project constraints and commands |
| Shared skills (SSOT) | `.agents/skills/` | Canonical playbooks synced cross-platform |
| Cursor skills mirror | `.cursor/skills/` | Generated copy (do not edit directly) |
| Cursor rules | `.cursor/rules/*.mdc` | Always-on, glob-scoped, and AI-decided rules |
| Cursor subagents | `.cursor/agents/*.md` | Phased implementer and reviewer roles |
| Working plans | `.cursor/phased-plans/*.md` | Local scratch plans (gitignored except `README.md`) |

## Editing Skills

1. Edit or add files **only** under `.agents/skills/`.
2. Run `make sync-agents` to mirror into `.cursor/skills/` (avoids fragile OS symlinks).
3. Run `make validate-agents` to verify frontmatter, size caps, and mirror parity.
