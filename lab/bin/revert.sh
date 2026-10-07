#!/usr/bin/env bash
# Night loop: throw away the worktree's uncommitted change.
set -euo pipefail; source "$(dirname "$0")/_env.sh"
git -C "$WT" checkout -- . && echo "reverted"
