#!/usr/bin/env bash
# Start the lab operator unattended. Usage: lab/bin/operator.sh night|morning
# Scheduled by launchd (lab/launchd/*.plist). Logs to lab/logs/.
set -uo pipefail
MODE="${1:?night|morning}"
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"

REPO="$(cd "$(dirname "$0")/../.." && pwd)"
export LAB="$REPO/lab"
export WT="${WT:-$HOME/labs/seekcurve-auto}"
export LAB_PY="$LAB/.venv/bin/python"
export SEEKCURVE_API="${SEEKCURVE_API:-http://localhost:8010}"
mkdir -p "$LAB/logs" "$LAB/summaries" "$LAB/content/drafts" "$LAB/results"
LOG="$LAB/logs/$MODE-$(date +%Y%m%d-%H%M).log"
exec >>"$LOG" 2>&1
echo "== operator $MODE start $(date)"

fail() { echo "FAIL: $1"; "$LAB/bin/notify.sh" "Lab operator ($MODE) failed: $1. Log: $LOG" || true; exit 1; }

# Worktree on lab/auto, where the operator edits the harness.
if [ ! -d "$WT" ]; then
  git -C "$REPO" worktree add -B lab/auto "$WT" master || fail "could not create worktree"
fi
git -C "$WT" checkout -- . 2>/dev/null   # drop half-finished edits from a crashed run
GOOD_REV="$(git -C "$WT" rev-parse HEAD)"

# Services: Ollama and the seekcurve API on 8010.
curl -sf localhost:11434/api/tags >/dev/null || fail "Ollama is not running"
STARTED_API=""
if ! curl -sf "$SEEKCURVE_API/graph/search?q=test&limit=1" >/dev/null; then
  (cd "$REPO" && PYTHONPATH=. .venv/bin/uvicorn api.main:app --port 8010 >>"$LAB/logs/api.log" 2>&1) &
  STARTED_API=$!
  for _ in $(seq 1 60); do curl -sf "$SEEKCURVE_API/graph/search?q=test&limit=1" >/dev/null && break; sleep 2; done
  curl -sf "$SEEKCURVE_API/graph/search?q=test&limit=1" >/dev/null || fail "API did not start on 8010"
fi
trap '[ -n "$STARTED_API" ] && kill "$STARTED_API" 2>/dev/null' EXIT

PROMPT="$(cat "$LAB/OPERATOR.md")

MODE=$MODE
Now: $(date '+%A %Y-%m-%d %H:%M %Z')
LAB=$LAB
WT=$WT
LAB_PY=$LAB_PY
SEEKCURVE_API=$SEEKCURVE_API"

# caffeinate keeps the Mac awake for the run. The operator reads untrusted email text from
# eval results, so it gets no general shell: only the fixed wrapper scripts below, edits to
# exactly the files OPERATOR.md allows, and no network tools. In -p mode anything not
# allowed is denied. The check after the run enforces the night rules again.
B="$LAB/bin"
caffeinate -i claude -p "$PROMPT" \
  --model "${OPERATOR_MODEL:-claude-sonnet-5-5}" \
  --add-dir "$WT" \
  --allowedTools \
    "Bash($B/eval_small.sh)" "Bash($B/referee.sh)" "Bash($B/keep.sh:*)" "Bash($B/revert.sh)" \
    "Bash($B/diff.sh)" "Bash($B/notify.sh:*)" "Bash($B/queue_draft.sh:*)" "Bash(date:*)" \
    "Read" "Grep" "Glob" \
    "Edit(/$WT/agents/email_triage/agent.py)" \
    "Edit(/$LAB/journal.md)" \
    "Edit(/$LAB/summaries/**)" \
    "Edit(/$LAB/content/drafts/**)" \
  --disallowedTools "Read(/$LAB/.env)" "Read(/$REPO/.env)" "Read(~/.ssh/**)" "WebFetch" "WebSearch" \
  || fail "claude exited non-zero"

if [ "$MODE" = night ]; then
  # Referee after the fact: lab/auto may only differ from where it started in agent.py.
  bad=$(git -C "$WT" diff --name-only "$GOOD_REV" HEAD | grep -v '^agents/email_triage/agent.py$' || true)
  if [ -n "$bad" ]; then
    git -C "$WT" reset -q --hard "$GOOD_REV"
    fail "operator committed forbidden files ($bad); lab/auto reset"
  fi
  git -C "$WT" checkout -- .
fi
echo "== operator $MODE done $(date)"
