#!/usr/bin/env bash
# Referee: reject a harness change that touches forbidden files or leaks eval answers.
# Usage: lab/bin/guard.sh <base-rev>   (run inside the worktree, checks <base-rev>..working tree)
# Exit 0 = clean, 1 = violation (reason on stderr).
set -uo pipefail
cd "$(dirname "$0")/../.."
BASE="${1:-HEAD}"
ALLOWED="agents/email_triage/agent.py"

changed=$( { git diff --name-only "$BASE"; git ls-files --others --exclude-standard; } | sort -u | grep -v '^$' || true)
for f in $changed; do
  case "$f" in
    "$ALLOWED") ;;
    *) echo "guard: forbidden file changed: $f" >&2; exit 1 ;;
  esac
done

# Any key fact from the eval appearing in an added line = leaked answer.
added=$(git diff "$BASE" -- "$ALLOWED" | grep '^+' | grep -v '^+++' | tr '[:upper:]' '[:lower:]')
facts=$("${LAB_PY:-lab/.venv/bin/python}" - <<'PY'
import sys; sys.path.insert(0, "agents")
from eval.dataset_v2 import EXAMPLES
for ex in EXAMPLES:
    for f in ex["key_facts"]:
        print(f.lower())
PY
)
while IFS= read -r fact; do
  [ -z "$fact" ] && continue
  if grep -qwF -- "$fact" <<<"$added"; then
    echo "guard: added line contains eval key fact: '$fact'" >&2; exit 1
  fi
done <<<"$facts"
exit 0
