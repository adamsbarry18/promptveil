# Product Surface Hygiene

Shared boundary rules for plan authors, `@phase-implementer`, and `@phase-reviewer`.

## Boundary

| Belongs in product (`apps/`, `packages/`, `docs/`) | Belongs only in local plans (`.cursor/phased-plans/`) |
| --- | --- |
| Durable semantic domain names (`shield`, entities, API routes) | Phase IDs (`P0`, `P1a`, …), plan filenames, orchestration notes |
| Current contracts, schemas, and thresholds | Ticket/decision shorthand used as runtime keys or tags |
| Current-state documentation | Migration diaries ("we moved X to Y because…") |
| Copy-pasteable commands and tests | Links into `.cursor/phased-plans/` |
| Single canonical vocabulary | Silent legacy alias maps or dual paths (unless explicitly allowed) |

## Rules When Implementing or Reviewing

1. **Name for durability** — Use names that remain meaningful after the plan closes.
2. **Docs describe current state** — Never embed phase chronology or PR narratives in durable docs.
3. **Tests assert contracts** — Assert behavior and edge cases, never ticket IDs.
4. **No silent drift** — Update SSOT files (`packages/provider-rules/`, `.agents/skills/`, `openapi.json`) via their scripts rather than editing generated targets.
5. **Do not weaken bars** — Never relax privacy rules, manifest permissions, regex timeouts, or detection assertions to turn a failing check green.

## Blocking Reviewer Signal (`Request changes`)

Fail the phase if touched product diffs introduce:

- Phase or plan references (`Pn`, `.cursor/phased-plans/...`) inside `apps/`, `packages/`, or `docs/`.
- Temporary codenames as schema keys, tags, or doc headings.
- Process narratives in durable documentation.
- Unapproved silent aliases or legacy fallbacks.
