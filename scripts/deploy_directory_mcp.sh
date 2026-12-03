#!/usr/bin/env bash
# Deploy only the landed directory connector to a dedicated Cloud Run service.
set -euo pipefail
repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
project="${CLOUDSDK_CORE_PROJECT:?Load the intended project using direnv exec .}"
region="${CLOUDSDK_COMPUTE_REGION:-us-central1}"
account="${CLOUDSDK_CORE_ACCOUNT:?Load the intended account using direnv exec .}"
service=decimalai-registry-mcp
runtime_sa="decimalai-registry-mcp@${project}.iam.gserviceaccount.com"

[[ "$account" == "hello@decimal.ai" ]] &&
  [[ "$(gcloud config get-value account 2>/dev/null)" == "$account" ]] &&
  [[ "$(gcloud config get-value project 2>/dev/null)" == "$project" ]] || {
    echo "Run via direnv exec . using the intended DecimalAI project and account." >&2
    exit 1
  }

git -C "$repo" fetch origin main
revision="$(git -C "$repo" rev-parse origin/main)"
git -C "$repo" cat-file -e "$revision:openai-plugin/decimalai-skill-intelligence/plugin.json" || {
  echo "Land the tested connector and OpenAI package first." >&2
  exit 1
}

# Stage only intended source, never the repo, configs or local credentials.
staging="$(mktemp -d)"
trap 'rm -rf "$staging"' EXIT
git -C "$repo" archive "$revision" pyproject.toml uv.lock README.md LICENSE Dockerfile.directory \
  decimalai_mcp/__init__.py decimalai_mcp/directory_api.py decimalai_mcp/directory_server.py |
  tar -xf - -C "$staging"
mv "$staging/Dockerfile.directory" "$staging/Dockerfile"

# This service needs no access to application data or secrets. The dedicated
# service account must exist; do not fall back to a privileged default identity.
gcloud iam service-accounts describe "$runtime_sa" --project "$project" >/dev/null
gcloud run deploy "$service" --project "$project" --region "$region" \
  --source "$staging" --service-account "$runtime_sa" --allow-unauthenticated \
  --min-instances 0 --max-instances 3 --cpu 1 --memory 512Mi \
  --concurrency 20 --timeout 60 --labels "source-commit=${revision:0:12}"
echo "Deployed source revision $revision."
echo "Map registry-mcp.decimal.ai to $service; verify TLS before submission."
