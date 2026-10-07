#!/usr/bin/env bash
# Start one evolve run on a benchmark, then score the winner on held-out and report.
# Usage: lab/evolve/start.sh <benchmark> [iterations] [seed_program]
#   seed_program defaults to the previous run's best (carried forward), else lab/harness/seed.py
set -uo pipefail
cd "$(dirname "$0")/../.."
REPO="$PWD"; LAB="$REPO/lab"; PY="$LAB/.venv/bin/python"
BENCH="${1:?benchmark}"; ITERS="${2:-40}"
export LAB_BENCH="$BENCH"
export LAB_RUN_ID="${BENCH}-$(date +%Y%m%d-%H%M)"
OUT="$LAB/runs/$LAB_RUN_ID"; mkdir -p "$OUT"
SEED="${3:-$(ls -t "$LAB"/runs/*/best/best_program.py 2>/dev/null | head -1)}"
SEED="${SEED:-$LAB/harness/seed.py}"
exec >>"$OUT/run.log" 2>&1
echo "== $LAB_RUN_ID start $(date) seed=$SEED iters=$ITERS"

PYTHONPATH="$REPO" "$PY" -c "from lab import ledger; ledger.start_run('$LAB_RUN_ID', '$BENCH', 'evolve', {'iterations': $ITERS, 'seed': '$SEED'})"
"$LAB/bin/notify.sh" "Evolve run started: $LAB_RUN_ID ($ITERS iterations, Qwen 3.8 → Gemma4)." || true

caffeinate -i env PYTHONPATH="$REPO" "$LAB/.venv/bin/openevolve-run" "$SEED" "$LAB/evolve/evaluator.py" \
  --config "$LAB/evolve/config.yaml" --output "$OUT" --iterations "$ITERS"
echo "== evolution finished $(date) exit=$?"

PYTHONPATH="$REPO" caffeinate -i "$PY" -m lab.evolve.finalize "$LAB_RUN_ID" "$BENCH" "$OUT"
echo "== $LAB_RUN_ID done $(date)"
