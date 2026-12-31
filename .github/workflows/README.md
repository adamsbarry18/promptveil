# GitHub Actions CI/CD

Automated validation, container publishing, branch sync, and multi-store extension releases for **PromptVeil**.

## Workflows

| Workflow | Trigger | Purpose |
| --- | --- | --- |
| `ci.yml` | Push / PR (`main`, `dev`), manual | Path-filtered monorepo checks (`validate`, `backend`, `extension`, `docker`) converging on a single **`CI Gate`** status check. |
| `sync-dev.yml` | Push to `main` | Automatically merges `main` into `dev` (opens a PR if conflicts or branch protection prevent pushing). |
| `release.yml` | Manual (`workflow_dispatch`) | Validates semver, runs all gates, bumps versions, packages store ZIPs + `SHA256SUMS.txt`, creates a draft GitHub Release, and optionally pushes `ghcr.io/<owner>/<repo>/backend` with SBOM & provenance attestations. |
| `publish-stores.yml` | Manual (`workflow_dispatch`) | Verifies the tag is on `main` (live mode), checks SHA-256 checksums, submits to Chrome Web Store / Edge Add-ons / Firefox AMO via `wxt submit`, and promotes the draft release. |

Local composite action: `.github/actions/publish-store/action.yml`.

## Branching Model

- `dev` — Integration branch. Feature branches and Dependabot PRs target `dev`.
- `main` — Production branch. Receives tested PRs from `dev`. Every push to `main` is synced back to `dev` by `sync-dev.yml`.

### Recommended Branch Protection (`main` and `dev`)

- Require pull request reviews before merging.
- Require status check: **`CI Gate`**.
- Require branches to be up to date before merging.

## Release & Store Publishing Flow

1. **Create a release draft** — Run `release.yml`:
   - `branch`: `main` (production) or `dev` (prerelease).
   - `version`: semver strictly greater than current `apps/extension/package.json` version (e.g. `1.0.1` or `1.1.0-beta.1`).
   - `publish_docker`: `true` to push the backend image to GHCR with SBOM + provenance.
2. **First-time store upload (manual)** — Before using automated store submission for the first time, manually upload the initial `*-chrome.zip`, `*-edge.zip`, and `*-firefox.zip` (+ `*-sources.zip`) on each developer console and complete initial review.
3. **Test credentials safely** — Run `publish-stores.yml` with `dry_run: true` and the target store toggles enabled.
4. **Publish live** — Merge the release tag into `main` (if built from `dev`), then run `publish-stores.yml` with `dry_run: false`. The draft GitHub Release is promoted to published once submissions succeed.

## GitHub Environment & Secrets

Create a GitHub Environment named **`extension-stores`** (Settings → Environments) and optionally require manual reviewers before live store secrets are exposed.

### Chrome Web Store (`wxt submit`)

- `CHROME_EXTENSION_ID` — Extension ID from the Chrome Web Store dashboard.
- `CHROME_PUBLISHER_ID` — Publisher ID (optional; cancels pending review before replacing a submission).
- `CHROME_CLIENT_ID`, `CHROME_CLIENT_SECRET`, `CHROME_REFRESH_TOKEN` — OAuth 2.0 credentials for the Chrome Web Store API.

### Microsoft Edge Add-ons (`wxt submit`, API v1.1)

- `EDGE_PRODUCT_ID` — Product ID from Microsoft Partner Center.
- `EDGE_CLIENT_ID`, `EDGE_API_KEY` — Publish API v1.1 credentials.

### Firefox Add-ons / AMO (`wxt submit`)

- `FIREFOX_GECKO_ID` — Optional override injected at build time in `apps/extension/wxt.config.ts`.
- `FIREFOX_ADDON_ID` — AMO add-on slug or ID.
- `FIREFOX_JWT_ISSUER`, `FIREFOX_JWT_SECRET` — API credentials from Mozilla Add-ons Developer Hub.

## Supply-Chain Security

- All third-party actions are pinned to full Node.js 24 commit SHAs with version comments and updated weekly by `.github/dependabot.yml`.
- Workflows follow least-privilege `permissions` declarations.
- Backend release images include native Docker BuildKit SBOM and provenance (`mode=max`) attestations.
