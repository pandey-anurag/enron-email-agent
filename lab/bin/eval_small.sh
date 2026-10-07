#!/usr/bin/env bash
# Night loop: run the full eval for small-harness against the worktree's agent.py.
set -euo pipefail; source "$(dirname "$0")/_env.sh"
cd "$WT" && SEEKCURVE_API="$SEEKCURVE_API" LAB_RESULTS="$LAB/results" "$LAB_PY" lab/runner.py \
  --model gemma4:latest --mode harness --label small-harness 2>&1 | grep -v "\[llm\]"
