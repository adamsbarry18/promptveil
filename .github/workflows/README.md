# GitHub Actions CI/CD

Automated validation, container publishing, Hugging Face Spaces deployment, branch sync, and multi-store extension releases for **PrivaPrompt**.

## Workflows

| Workflow | Trigger | Purpose |
| --- | --- | --- |
| `ci.yml` | Push / PR (`main`, `dev`), manual | Path-filtered monorepo checks (`validate`, `backend`, `extension`, `docker`) converging on a single **`CI Gate`** status check. |
| `sync-dev.yml` | Push to `main` | Automatically merges `main` into `dev` (opens a PR if conflicts or branch protection prevent pushing). |
| `deploy-backend.yml` | Manual (`workflow_dispatch`) & reusable (`workflow_call`) | Validates the backend, syncs a clean runtime bundle to **Hugging Face Spaces**, polls `/health`, and optionally pushes `ghcr.io/<owner>/<repo>/backend` with SBOM & provenance attestations. |
| `release.yml` | Manual (`workflow_dispatch`) | Validates semver, runs all gates, bumps versions, packages store ZIPs + `SHA256SUMS.txt`, creates a draft GitHub Release, optionally pushes the GHCR Docker image, and optionally calls `deploy-backend.yml` to update Hugging Face Spaces (`main` only). |
| `publish-stores.yml` | Manual (`workflow_dispatch`) | Verifies the tag is on `main` (live mode), checks SHA-256 checksums, submits to Chrome Web Store / Edge Add-ons / Firefox AMO via `wxt submit`, and promotes the draft release. |

Local composite action: `.github/actions/publish-store/action.yml`.

## Branching Model

- `dev` - Integration branch. Feature branches and Dependabot PRs target `dev`.
- `main` - Production branch. Receives tested PRs from `dev`. Every push to `main` is synced back to `dev` by `sync-dev.yml`.

### Recommended Branch Protection (`main` and `dev`)

- Require pull request reviews before merging.
- Require status check: **`CI Gate`**.
- Require branches to be up to date before merging.

## Deployment Scenarios (after merging PRs into `main`)

### 1. Backend-only update (Presidio, OCR, PDF/DOCX/XLSX, API)

No need to republish the browser extensions:

1. Open **Actions → Deploy Backend → Run workflow**.
2. Set `ref`: `main`, `deploy_huggingface`: `true`, `publish_docker`: `true`, `verify_health`: `true`.
3. The workflow runs backend checks, syncs `apps/backend` + `deploy/huggingface` (preserving the remote `sdk_version:` header), verifies `/health`, and updates `ghcr.io/<owner>/<repo>/backend:latest`.

### 2. Extension-only update (UI, rules, providers)

1. Open **Actions → Build Release → Run workflow**:
   - `branch`: `main` (production) or `dev` (prerelease)
   - `version`: semver strictly greater than current `apps/extension/package.json` version (e.g. `1.0.3`)
   - `publish_docker`: `false`
   - `deploy_huggingface`: `false`
2. Open **Actions → Publish Extension to Stores → Run workflow**:
   - Test safely first with `release_tag`: `v1.0.3`, target store toggles enabled, `dry_run`: `true`.
   - Re-run with `dry_run`: `false` to submit to Chrome Web Store / Edge Add-ons / Firefox AMO and promote the draft GitHub Release to published.

### 3. Combined Backend + Extension update

1. Open **Actions → Build Release → Run workflow** on `main` with `publish_docker: true` and `deploy_huggingface: true`.
2. Once green, run **Publish Extension to Stores** (`dry_run: true` → `dry_run: false`).

## Step-by-Step Setup: GitHub Environments, Variables & Secrets

Go to your GitHub repository → **Settings → Environments**.

### A. Environment `huggingface-space`

Create an environment named **`huggingface-space`** (optionally enable *Required reviewers* if you want an approval gate before deploying).

1. **Create a Hugging Face Write token**:
   - Open https://huggingface.co/settings/tokens → **Create new token**.
   - Type: **Fine-grained**.
   - Name: `privaprompt-github-actions`.
   - Under **Repositories permissions**, grant **Write access to contents** scoped to your Space repository (e.g. `adams21/privaprompt-backend`).
   - Copy the generated token (`hf_...`).
2. **Add to GitHub → Settings → Environments → `huggingface-space`**:
   - **Secret** `HF_TOKEN`: paste the `hf_...` token.
   - **Variable** `HF_SPACE_REPO`: `<username>/<space-name>` (e.g. `adams21/privaprompt-backend`).
   - **Variable** `HF_SPACE_URL` *(optional)*: custom Space HTTPS URL if different from `https://<username>-<space-name>.hf.space`.

### B. Environment `extension-stores`

> **First-time store upload:** Before automating submissions, each extension must be uploaded manually once on its developer console and pass its initial review.

Create an environment named **`extension-stores`** (recommended: enable *Required reviewers* before exposing live store secrets).

Tip: WXT includes an interactive helper to inspect and prepare store credentials:

```bash
cd apps/extension
npx wxt submit init
```

#### 1. Chrome Web Store (`wxt submit`)

- **Secret** `CHROME_EXTENSION_ID`: 32-character ID from the Chrome Web Store Developer Dashboard (e.g. `gkpnfbcblehajgbmjjkojonljbodkmnj`).
- **Secret** `CHROME_PUBLISHER_ID` *(optional)*: Publisher ID from the Chrome Web Store dashboard; when set, cancels any pending review before replacing a submission.
- **OAuth 2.0 credentials** (`CHROME_CLIENT_ID`, `CHROME_CLIENT_SECRET`, `CHROME_REFRESH_TOKEN`):
  1. Open https://console.cloud.google.com/ → create or select a project.
  2. Enable the **Chrome Web Store API** under **APIs & Services → Library**.
  3. Configure the **OAuth consent screen** (External, add your developer email as a test user, or publish the app so refresh tokens do not expire after 7 days).
  4. Under **APIs & Services → Credentials**, create an **OAuth client ID** (Desktop app) and copy `CHROME_CLIENT_ID` and `CHROME_CLIENT_SECRET`.
  5. Authorize once with scope `https://www.googleapis.com/auth/chromewebstore` (e.g. via `npx wxt submit init` or Google OAuth Playground using your own credentials) and save the resulting `CHROME_REFRESH_TOKEN`.

#### 2. Microsoft Edge Add-ons (`wxt submit`, API v1.1)

1. Open https://partner.microsoft.com/dashboard/microsoftedge → **Publish API**.
2. Click **Create API credentials** (or **Enable API**) to generate your Client ID and API Key.
3. Add these secrets in `extension-stores`:
   - `EDGE_PRODUCT_ID`: Product ID from your extension overview page (UUID format).
   - `EDGE_CLIENT_ID`: Publish API v1.1 client ID.
   - `EDGE_API_KEY`: Publish API v1.1 API key.

#### 3. Firefox Add-ons / AMO (`wxt submit`)

1. Open https://addons.mozilla.org/developers/addon/api/key/ and generate API credentials.
2. Add these secrets in `extension-stores`:
   - `FIREFOX_ADDON_ID`: AMO add-on slug or gecko ID (e.g. `privaprompt@privaprompt.dev`).
   - `FIREFOX_JWT_ISSUER`: JWT issuer key.
   - `FIREFOX_JWT_SECRET`: JWT secret key.
   - `FIREFOX_GECKO_ID` *(optional)*: override injected at build time in `apps/extension/wxt.config.ts`.

## Supply-Chain Security

- All third-party actions are pinned to full Node.js 24 commit SHAs with version comments and updated weekly by `.github/dependabot.yml`.
- Workflows follow least-privilege `permissions` declarations.
- Backend release images include native Docker BuildKit SBOM and provenance (`mode=max`) attestations.
- Hugging Face Git authentication uses an ephemeral `GIT_ASKPASS` helper (cleaned up on exit; tokens are never written into remote URLs, CLI arguments, or `.git/config`).
