#!/usr/bin/env bash
# Night loop: check the worktree's uncommitted change with guard.sh.
set -uo pipefail; source "$(dirname "$0")/_env.sh"
cd "$WT" && LAB_PY="$LAB_PY" lab/bin/guard.sh HEAD && echo "referee: clean"
