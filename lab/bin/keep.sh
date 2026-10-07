#!/usr/bin/env bash
# Night loop: commit the worktree change. Usage: keep.sh "<message>"
set -euo pipefail; source "$(dirname "$0")/_env.sh"
git -C "$WT" commit -q -am "lab: ${1:?message}" && git -C "$WT" log --oneline -1
