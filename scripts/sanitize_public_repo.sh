#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT_DIR}"

echo "== PatchPilot public repo sanitization =="

echo "-- banned internal markers"
if rg -n -i '\b(xingu|cerc|kyp)\b' . \
  --glob '!node_modules/**' \
  --glob '!dist/**' \
  --glob '!scripts/sanitize_public_repo.sh' \
  --glob '!.git/**'; then
  echo "Found banned internal markers."
  exit 1
fi

echo "-- internal URL patterns"
if rg -n 'dev\.azure\.com|googleapis\.com|console\.cloud\.google\.com|atlassian\.net' . \
  --glob '!node_modules/**' \
  --glob '!dist/**' \
  --glob '!scripts/sanitize_public_repo.sh' \
  --glob '!.git/**'; then
  echo "Found internal or cloud-console URL patterns."
  exit 1
fi

echo "-- possible cloud resource names"
if rg -n 'serviceaccount|bucket|project_id|firestore|cloud tasks|artifact registry' . \
  --glob '!node_modules/**' \
  --glob '!dist/**' \
  --glob '!scripts/sanitize_public_repo.sh' \
  --glob '!.git/**'; then
  echo "Found deployment-specific resource markers that should be reviewed."
  exit 1
fi

if command -v gitleaks >/dev/null 2>&1; then
  echo "-- gitleaks"
  gitleaks detect --source . --no-banner
else
  echo "-- gitleaks skipped (not installed)"
fi

echo "Sanitization checks passed."
