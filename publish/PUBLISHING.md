# InfiniBot CI & Chrome Web Store Publishing Pipeline

This repository uses two GitHub Actions workflows with zero third-party publish actions (stdlib Python + Node only):

- **`.github/workflows/ci.yml`** - Runs on every PR and push to `master`: checks JS syntax (`node --check`), validates `extension/manifest.json` and assets (`publish/build.py`), runs extension smoke tests (`publish/smoke_test.js`), runs publisher unit tests (`publish/test_publish.py`), and uploads a downloadable Chrome `.zip` artifact.
- **`.github/workflows/publish.yml`** - Runs on version tags (`v*.*.*`) or manually from the **Actions** tab:
  - Runs syntax checks, smoke tests, and validates that the git tag matches `extension/manifest.json` version.
  - Creates (or updates) a GitHub Release with the packaged `.zip` attached.
  - Uploads (and optionally publishes) the zip via **Chrome Web Store API v2** (`publish/publish_cws.py`).

## One-Time Chrome Web Store API v2 Setup (Service Account + GitHub OIDC)

Zero static secrets or refresh tokens are stored in GitHub. GitHub Actions authenticates to Google Cloud via **OIDC Workload Identity Federation** (`google-github-actions/auth@v2`) and mints a short-lived Bearer token scoped to `https://www.googleapis.com/auth/chromewebstore`.

Defaults configured in `publish/publish_cws.py` and `.github/workflows/publish.yml`:
- Publisher ID: `5205344e-c7ba-433c-a770-beaa131b98e0`
- Production Extension ID: `ficobppkdenjhpdgfidplhdfefaedehn`
- GCP Project: `putnam-chrome-extensions` (`961198167511`)
- Service Account: `cws-publisher@putnam-chrome-extensions.iam.gserviceaccount.com`
- WIF Provider: `projects/961198167511/locations/global/workloadIdentityPools/github-actions/providers/github`

Because Chrome Web Store allows one service account per publisher account, `InfiniBot` reuses the existing `cws-publisher` service account already linked to the publisher account.

### Required One-Time IAM Binding

Run this single `gcloud` command once to allow `chrisputnam9/InfiniBot` GitHub Actions workflows to mint short-lived tokens for `cws-publisher`:

```bash
gcloud iam service-accounts add-iam-policy-binding cws-publisher@putnam-chrome-extensions.iam.gserviceaccount.com --project=putnam-chrome-extensions --role="roles/iam.workloadIdentityUser" --member="principalSet://iam.googleapis.com/projects/961198167511/locations/global/workloadIdentityPools/github-actions/attribute.repository/chrisputnam9/InfiniBot"
```

After adding the IAM binding, verify from the **Actions** tab: run **Publish Extension -> Run workflow** with `target = check-only`.

Local CLI verification (using `gcloud` service account impersonation):
```bash
CHROME_ACCESS_TOKEN="$(gcloud auth print-access-token \
  --impersonate-service-account=cws-publisher@putnam-chrome-extensions.iam.gserviceaccount.com \
  --scopes=https://www.googleapis.com/auth/chromewebstore)" \
  python3 publish/publish_cws.py --check-only
```

(`publish_cws.py` also accepts legacy `CHROME_CLIENT_ID` / `CHROME_CLIENT_SECRET` / `CHROME_REFRESH_TOKEN` env vars if `CHROME_ACCESS_TOKEN` is unset.)

## How to Release a New Version

1. Bump `"version"` in `extension/manifest.json` (semver `X.Y.Z`) and merge to `master`.
2. Optional dry run: run **Actions -> Publish Extension -> Run workflow** with `target = draft` or `check-only`.
3. Ship to GitHub Release + Chrome Web Store in one tag:
   ```bash
   git checkout master && git pull
   git tag v1.1.0
   git push origin v1.1.0
   ```
