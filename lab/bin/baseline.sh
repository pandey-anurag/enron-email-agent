#!/usr/bin/env bash
# Run the 2x2 baseline: {small, big} x {naive, harness} over the full eval.
set -uo pipefail
cd "$(dirname "$0")/../.."
export SEEKCURVE_API="${SEEKCURVE_API:-http://localhost:8010}"
SMALL="${SMALL:-gemma4:latest}"
BIG="${BIG:-qwen3:32b}"
run() { lab/.venv/bin/python lab/runner.py --model "$1" --mode "$2" --label "$3" 2>&1 | grep -v "\[llm\]"; }
run "$SMALL" naive   small-naive
run "$SMALL" harness small-harness
run "$BIG"   naive   big-naive
run "$BIG"   harness big-harness
