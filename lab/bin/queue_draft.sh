#!/usr/bin/env bash
# Insert a markdown post as a 'draft' into the soc_media dashboard DB for human approval.
set -euo pipefail
source "$(dirname "$0")/../.env"
"$(dirname "$0")/../.venv/bin/python" - "$1" "$CONTENT_DB" <<'PY'
import sqlite3, sys
from datetime import datetime, timezone
path, db = sys.argv[1], sys.argv[2]
body = open(path).read().strip()
now = datetime.now(timezone.utc).isoformat()
con = sqlite3.connect(db)
cur = con.execute(
    "INSERT INTO content_item (type, source_project, body, status, created_at, updated_at) "
    "VALUES ('linkedin_post', ?, ?, 'draft', ?, ?)", (f"lab:{path.rsplit('/',1)[-1]}", body, now, now))
con.commit()
print(f"queued draft #{cur.lastrowid}")
PY
