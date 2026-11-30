#!/bin/bash
# How mac-arm64-smoke ended in a release run: passed, failed or not-run.
# Usage: packaging/mac/arm64_smoke_status.sh OWNER/REPO RUN_ID   (needs gh and the actions: read permission)
#   failed   a leg got an Apple silicon machine, ran, and did not pass (whatever the other leg did)
#   passed   a leg ran and passed, and none failed
#   not-run  no leg got a machine (GitHub cancels a job its pool cannot serve after about 15 minutes, with no steps)
set -euo pipefail
gh api "repos/$1/actions/runs/$2/jobs?per_page=100" --jq '
  [.jobs[] | select(.name | startswith("mac-arm64-smoke"))] as $legs
  | if any($legs[]; (.steps | length) > 0 and .conclusion != "success") then "failed"
    elif any($legs[]; .conclusion == "success") then "passed"
    else "not-run" end'
