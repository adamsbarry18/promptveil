# Privacy Policy — PrivaPrompt

**Last updated:** January 1, 2027

PrivaPrompt is an open-source (MIT-licensed), local-first AI privacy shield designed to prevent accidental leakage of sensitive data when interacting with generative AI websites.

Source code: <https://github.com/adamsbarry18/privaprompt>

## 1. Summary & Zero-Collection Pledge

- **No accounts or authentication required.**
- **No telemetry, no analytics, no tracking pixels, no advertising.**
- **No sale, rental, or sharing of user data with third parties.**
- **No raw prompts, messages, or uploaded files are ever logged or persisted** by PrivaPrompt.

## 2. How Your Data Is Processed

PrivaPrompt supports two processing modes that you control directly from the extension popup (**System → Settings → Analysis mode**):

### Local Mode (In-Browser DLP)
- Prompt scanning, detection, and anonymization run **100% locally inside your browser**.
- Your prompt text never leaves your device (except when you explicitly choose to send it to the AI website you are using).

### Hybrid / Server Mode (Optional Analysis Server)
- By default, the extension points to **`http://localhost:8000`** (your own local machine).
- When an analysis server is explicitly configured by you and reachable, prompts and/or uploaded files (PDF, DOCX, XLSX, CSV, TXT, images for OCR) are sent **directly from your browser to that configured URL** for scanning and in-place redaction.
- The open-source PrivaPrompt backend (`apps/backend`) is **stateless**: it processes payloads in memory, has no database, stores no uploaded files to disk permanently, and does not log raw prompt or file content.
- If the configured server is unreachable in Hybrid mode, PrivaPrompt gracefully falls back to local in-browser prompt protection without blocking your workflow.

## 3. Data Stored Locally in Your Browser

PrivaPrompt stores only configuration and metadata locally using `browser.storage.local`:

- Enabled/disabled detection rules, custom banned words, and custom regular expressions.
- Enabled/disabled AI provider entries and any custom AI websites you add.
- Interface preferences (language, theme, analysis mode, server URL, quick-action override).
- **Metadata-only activity counters/history**: timestamp, provider name, hostname, source type (`prompt` / `file`), action taken (`allow` / `alert` / `sanitize` / `block`), engine badge, entity category labels (e.g., `EMAIL_ADDRESS`, `IBAN_CODE`), and match count. **Never** raw prompt text, detected values, or file contents.

You can clear the activity log or reset all extension data at any time from **System → Settings** in the popup.

## 4. Browser Permissions Justification

PrivaPrompt requests the minimum permissions needed to operate:

- **`storage`**: Persist your local rules, provider settings, UI preferences, and metadata-only activity counters.
- **`tabs`**: Display the protection status of the active tab in the popup and stream file-scan progress updates back to the originating tab.
- **`scripting`**: Run the `MAIN`-world prompt protection script reliably across supported AI web applications.
- **`alarms`**: Schedule automatic resumption after a temporary 15-minute pause.
- **`host_permissions` (`https://*/*`, `http://localhost/*`, `http://127.0.0.1/*`)**:
  - Protect built-in AI websites (ChatGPT, Claude, Gemini, Grok, Perplexity, DeepSeek, Mistral Le Chat) as well as any custom AI website you explicitly add in the **Providers** tab.
  - Communicate with your optional local or self-hosted analysis server.

## 5. Public Demo Server Disclaimer

If you voluntarily connect the extension to a **public/community demo server** (such as a Hugging Face Space), remember that data sent to any remote server leaves your device. **Never send real personal, financial, medical, or confidential business documents to a public demo instance.** Always use fictional test data on public demos, or self-host `apps/backend` locally for real documents.

## 6. Changes & Contact

PrivaPrompt is maintained as an open-source project by **Adams** ([@adamsbarry18](https://github.com/adamsbarry18)).

- Privacy questions or security reports: <https://github.com/adamsbarry18/privaprompt/issues>
- Security policy: [SECURITY.md](SECURITY.md)
