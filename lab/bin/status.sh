#!/usr/bin/env bash
# One-screen status of the lab: schedules, services, scoreboard, last night, drafts.
# Usage: lab/bin/status.sh
set -uo pipefail
source "$(dirname "$0")/_env.sh"
source "$LAB/.env" 2>/dev/null || true
h() { printf '\n\033[1m%s\033[0m\n' "$1"; }

h "Schedules (launchd)"
for m in night morning; do
  if launchctl list | grep -q "com.seekcurve.lab.$m"; then echo "  $m: loaded"; else echo "  $m: NOT loaded"; fi
done
echo "  night 01:00 → improve harness   morning 07:00 → summary + drafts + Telegram"

h "Running now"
running=$(ps -axo command | grep -E "^[^ ]*[Pp]ython[^ ]* lab/runner.py|operator.sh (night|morning)" | grep -v grep \
  | sed -E 's/.*runner.py .*--label ([^ ]+).*/eval: \1/; s/.*operator.sh (night|morning).*/operator: \1 run/' | sort -u)
[ -n "$running" ] && sed 's/^/  /' <<<"$running" || echo "  nothing"

h "Services"
curl -sf localhost:11434/api/tags >/dev/null && echo "  Ollama: up" || echo "  Ollama: DOWN"
curl -sf "$SEEKCURVE_API/graph/search?q=t&limit=1" >/dev/null && echo "  API $SEEKCURVE_API: up" || echo "  API $SEEKCURVE_API: down (operator starts it when needed)"

h "Scoreboard (latest full run per label · best small-harness)"
"$LAB_PY" - "$LAB/results/index.jsonl" <<'PY'
import json, sys
try:
    rows = [json.loads(l) for l in open(sys.argv[1]) if l.strip()]
except FileNotFoundError:
    rows = []
rows = [r for r in rows if r["n"] >= 15]
latest = {}
for r in rows:
    latest[r["label"]] = r
for label in ["small-naive", "small-harness", "big-naive", "big-harness"]:
    r = latest.get(label)
    print(f"  {label:14} " + (f"{r['score']*100:5.1f}%  ({r['perfect']}/{r['n']} perfect, {r['minutes']} min, {r['at'][:16]})" if r else "  —"))
sh = [r for r in rows if r["label"] == "small-harness"]
if sh:
    print(f"  best small-harness: {max(r['score'] for r in sh)*100:.1f}% over {len(sh)} runs")
PY

h "Harness changes kept (branch lab/auto)"
git -C "$WT" log --oneline master..lab/auto 2>/dev/null | sed 's/^/  /' | head -10
[ -z "$(git -C "$WT" log --oneline master..lab/auto 2>/dev/null)" ] && echo "  none yet"

h "Journal (last 8 lines)"
tail -8 "$LAB/journal.md" 2>/dev/null | sed 's/^/  /' || echo "  no journal yet (first night run writes it)"

h "Drafts waiting for approval (dashboard)"
if [ -n "${CONTENT_DB:-}" ] && [ -f "$CONTENT_DB" ]; then
  sqlite3 "$CONTENT_DB" "select '  #'||id||' '||source_project||' · '||substr(replace(body,char(10),' '),1,60) from content_item where status='draft' and source_project like 'lab:%' order by id desc limit 6;"
  [ -z "$(sqlite3 "$CONTENT_DB" "select 1 from content_item where status='draft' and source_project like 'lab:%' limit 1;")" ] && echo "  none"
fi

h "Last logs"
ls -t "$LAB/logs" 2>/dev/null | grep -E '^(night|morning)' | head -3 | sed "s|^|  $LAB/logs/|"
grep -l FAIL "$LAB"/logs/*.log 2>/dev/null | tail -3 | sed 's/^/  FAILED: /'
echo
