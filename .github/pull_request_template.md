## Summary

<!-- Briefly describe what this PR changes and why. -->

## Checklist

- [ ] PR targets `dev` (or `main` for a release promotion / hotfix).
- [ ] Tests and linters pass locally (`make test && make lint`).
- [ ] No raw prompts, file contents, filenames, or secret values are logged or persisted.
- [ ] Extension manifest permissions stay minimal (`storage`, `tabs`, `scripting`, `alarms`).
- [ ] If provider or policy catalogs changed: ran `make sync-rules && make validate-rules`.
- [ ] If agent skills changed: ran `make sync-agents && make validate-agents`.
- [ ] If backend API routes/schemas changed: regenerated `apps/backend/openapi.json`.
- [ ] No secrets, `.env` files, or local model weights committed.

## Verification

<!-- Paste key commands run and their results. -->
