#!/usr/bin/env bash
# What is the lab doing right now? Usage: lab/bin/status.sh [run_id]   (default: latest run)
set -uo pipefail
cd "$(dirname "$0")/../.."
DB=lab/ledger.db
b() { printf '\n\033[1m%s\033[0m\n' "$1"; }

RUN="${1:-$(sqlite3 "$DB" "select id from runs order by started desc limit 1" 2>/dev/null)}"
[ -z "$RUN" ] && { echo "no runs yet"; exit 0; }
LOG="lab/runs/$RUN/run.log"

b "Run: $RUN"
sqlite3 "$DB" "select '  started '||substr(started,1,16)||'  ·  '||coalesce('finished '||substr(finished,1,16),'running')||'  ·  '||config from runs where id='$RUN'"

b "Right now"
if pgrep -f "lab.harness.run" >/dev/null; then
  echo "  Gemma is answering questions for a candidate (sandboxed eval)"
elif pgrep -f "lab.evolve.finalize" >/dev/null; then
  echo "  Finalize: scoring contenders on held-out, writing report and post"
elif pgrep -f "openevolve-run" >/dev/null; then
  echo "  Qwen is writing the next code change"
else
  echo "  nothing running"
fi
ollama ps 2>/dev/null | awk 'NR>1 {print "  loaded: "$1" ("$5")"}'
[ -f "$LOG" ] && grep -E "Iteration [0-9]+|New best" "$LOG" | tail -1 | cut -c1-160 | sed 's/^/  last: /'

b "Candidates (latest first)"
sqlite3 -column "$DB" "select id as '#', substr(created,12,5) as time, stage, printf('%.1f%%', score*100) as score, n,
  case when flags like '%\"hard\": [\"%' then 'DISQUALIFIED' when flags like '%\"soft\": [\"%' then 'soft flag' else '' end as flags
  from candidates where run_id='$RUN' order by id desc limit 10" | sed 's/^/  /'

b "Best so far (train, scored on all questions)"
sqlite3 "$DB" "select '  '||printf('%.1f%%', max(score)*100)||' over '||count(*)||' fully scored candidates' from candidates
  where run_id='$RUN' and stage in ('stage2','full')"

b "Look closer"
echo "  dashboard:  http://localhost:8600"
echo "  live log:   tail -f $LOG"
echo "  Qwen's last change:  ls -t lab/runs/$RUN/checkpoints 2>/dev/null; or click a candidate in the dashboard"
echo
