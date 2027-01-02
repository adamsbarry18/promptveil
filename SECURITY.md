# Security Policy

## Threat Model

PrivaPrompt is designed to prevent **accidental data leakage** when users interact with generative AI web interfaces:
- Accidental copy-paste of PII, secrets, API keys, IBANs, payment cards, or government IDs.
- Inadvertent uploads of confidential PDF, spreadsheet, text, or image documents.

PrivaPrompt is **not** designed to prevent:
- Determined malicious insiders bypassing their own browser.
- Prompt injection attacks targeting the remote LLM itself.

## Privacy & Security Architecture

- **Stateless backend**: No database, no authentication cookies, no prompt persistence.
- **Nonce-authenticated page messaging**: The content script generates a cryptographic nonce per injection and validates it on every `window.postMessage` exchange with the page-context interceptor.
- **Upload hardening**: Magic-byte validation (`python-magic`), strict byte/page/pixel limits, and XLSX zip-bomb / XML entity (`defusedxml`) defenses.
- **Regex safety**: Pattern length caps and execution timeouts prevent ReDoS attacks.
- **Zero telemetry**: No third-party crash reporting or analytics SDKs.
- **Local-only storage**: User rules, providers, and metadata-only activity logs stay inside `browser.storage.local`.

## Reporting a Vulnerability

Please report security vulnerabilities responsibly by opening a private [GitHub Security Advisory](https://github.com/adamsbarry18/privaprompt/security/advisories/new) instead of a public issue. Include steps to reproduce, affected version, and potential impact.
