# Shared paths for the operator's wrapper scripts. Sourced, not run.
LAB="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WT="${WT:-$HOME/labs/seekcurve-auto}"
LAB_PY="$LAB/.venv/bin/python"
SEEKCURVE_API="${SEEKCURVE_API:-http://localhost:8010}"
