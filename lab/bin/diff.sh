#!/usr/bin/env bash
# Show the worktree's uncommitted change and the last kept commits (read-only).
set -euo pipefail; source "$(dirname "$0")/_env.sh"
git -C "$WT" diff; git -C "$WT" log --oneline -10
