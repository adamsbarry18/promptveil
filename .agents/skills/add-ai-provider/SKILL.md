---
name: add-ai-provider
description: >-
  Adds or updates a supported generative AI provider (ChatGPT, Claude, Mistral,
  Gemini, DeepSeek, Perplexity, etc.) in PrivaPrompt's declarative catalog. Use
  when the user asks to support a new AI chat site, fix broken prompt
  interception, or update a provider URL pattern or promptPath.
---

# Add or Update an AI Provider

PrivaPrompt uses a declarative JSON catalog at `packages/provider-rules/providers.json` - adding a provider requires zero backend changes.

Reference: [docs/add-provider.md](../../../docs/add-provider.md) and `packages/provider-rules/schema/provider.schema.json`.

## Steps

1. **Gather endpoint metadata**
   - Domain(s) (e.g., `chat.deepseek.com`).
   - Request URL pattern matching prompt submissions (e.g., `/api/v0/chat/completion`).
   - JSON path to the prompt text (`promptPath`), plus optional `fileUploadSelectors`.
   - Never commit personal auth tokens, session IDs, or private/internal URLs.

2. **Edit the SSOT catalog**
   - Add or update the entry in `packages/provider-rules/providers.json` conforming to `packages/provider-rules/schema/provider.schema.json`.
   - Do **not** edit `apps/extension/src/data/providers.json` directly.

3. **Verify `promptPath` traversal**
   - Check `apps/extension/src/interceptor/prompt.ts` supports the required path shape:
     - Simple key: `prompt`
     - Nested object/array with numeric keys: `0.json.content[0].text`
     - Negative array index: `messages[-1].content.parts` (must preserve non-string elements such as image attachments).

4. **Sync and validate catalogs**
   ```bash
   make sync-rules && make validate-rules
   ```

5. **Add unit tests**
   - Add extraction and sanitized replacement cases in `apps/extension/tests/interceptor-prompt.test.ts` (including preserving non-string attachments when applicable).

6. **Run extension checks**
   ```bash
   cd apps/extension && npm test && npm run typecheck && npm run lint && npm run build:chrome
   ```

## Manual Verification Checklist

Load `apps/extension/.output/chrome-mv3` and confirm on the target site:

1. Popup **Shield** tab shows `<Provider> • Protected`.
2. Sending a prompt containing `test@example.com` triggers `PolicyModal` with `<EMAIL_ADDRESS_1>`.
3. Uploading a `.txt` or `.pdf` with a banned word triggers scanning (with FastAPI backend running).
