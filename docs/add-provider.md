# Adding a New AI Provider

PrivaPrompt uses a declarative JSON catalog at `packages/provider-rules/providers.json`. Adding a provider requires zero backend changes.

## 1. Edit `packages/provider-rules/providers.json`

Add a new entry conforming to `packages/provider-rules/schema/provider.schema.json`:

```json
{
  "id": "deepseek",
  "name": "DeepSeek",
  "vendor": "DeepSeek",
  "category": "chat_assistant",
  "description": "DeepSeek conversational AI assistant.",
  "website": "https://chat.deepseek.com",
  "domains": ["chat.deepseek.com"],
  "enabled": true,
  "promptProtection": true,
  "fileProtection": true,
  "requestConfigs": [
    {
      "name": "chat",
      "urlPattern": "/api/v0/chat/completion",
      "promptPath": "prompt",
      "fileUploadSelectors": ["input[type=\"file\"]"]
    }
  ]
}
```

### Supported `promptPath` Syntax
- Simple key: `prompt`
- Nested object/array: `0.json.content[0].text`
- Negative array index: `messages[-1].content.parts` (preserves non-string elements like image attachments)

## 2. Sync & Validate

```bash
make sync-rules
make validate-rules
```

## 3. Test the Extension

```bash
cd apps/extension
npm test
npm run build:chrome
```

Open the provider in Chrome/Edge/Firefox and confirm:
1. Popup **Shield** tab displays `<Provider> • Protected`.
2. Sending a prompt containing `test@example.com` opens the **PolicyModal** with `<EMAIL_ADDRESS_1>`.
3. Uploading a `.txt` or `.pdf` with a banned word triggers scanning (when FastAPI backend is running).

> **Tip**: Users can also add personal custom providers directly from the **Providers** tab inside the extension popup without modifying the repository.
