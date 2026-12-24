#!/usr/bin/env bash
# Run counts per workflow, for report Section 5. Needs the GitHub CLI (gh auth login).
set -euo pipefail
for wf in CI CD E2E; do
  echo "$wf"
  gh run list --workflow "$wf" --limit 500 --json conclusion --jq 'group_by(.conclusion) | map("  \(.[0].conclusion): \(length)") | .[]'
done
