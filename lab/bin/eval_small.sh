#!/usr/bin/env bash
# Night loop: run the full eval for small-harness against the worktree's agent.py.
# agent.py is written by the operator, so it runs inside a sandbox (eval.sb): localhost-only
# network (Ollama, API), writes only to lab/results and temp, no reads of secrets.
set -euo pipefail; source "$(dirname "$0")/_env.sh"
cd "$WT"
PYTHONDONTWRITEBYTECODE=1 SEEKCURVE_API="$SEEKCURVE_API" LAB_RESULTS="$LAB/results" \
  sandbox-exec -f "$LAB/bin/eval.sb" -D LAB="$LAB" -D REPO="$(dirname "$LAB")" -D WT="$WT" -D HOME="$HOME" \
  "$LAB_PY" lab/runner.py --model gemma4:latest --mode harness --label small-harness 2>&1 | grep -v "\[llm\]"
