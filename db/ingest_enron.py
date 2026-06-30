"""
Ingest a subset of the Enron corpus into mail_folders / mail_messages.

Source: data/enron/emails.csv  (wcukierski/enron-email-dataset on Kaggle)
CSV columns: file (maildir path), message (raw RFC 2822 text)

We pick the 5 employees with the most messages and load up to MAX_PER_FOLDER
messages per folder, leaving UNREAD_RATIO of them unread for the agent to triage.

Run:
    PYTHONPATH=. .venv/bin/python db/ingest_enron.py
"""
import csv
import email
import json
import random
import re
import sys
import uuid
from collections import defaultdict
from pathlib import Path

csv.field_size_limit(sys.maxsize)

from db.database import get_connection, init_db

CSV_PATH = Path("data/enron/emails.csv")
MAX_PER_FOLDER = 40       # cap per folder to keep the DB fast
TOP_EMPLOYEES = 5         # how many Enron employees to include
UNREAD_RATIO = 0.25       # fraction of messages left unread (for the agent)
SEED = 42

FOLDER_NAME_MAP = {
    "inbox": "INBOX",
    "sent": "Sent Items",
    "sent_items": "Sent Items",
    "sent_mail": "Sent Items",
    "drafts": "Drafts",
    "trash": "Trash",
    "deleted_items": "Trash",
    "calendar": "Calendar",
    "notes_inbox": "Notes",
    "all_documents": "Documents",
}


def _norm_folder(raw: str) -> str:
    return FOLDER_NAME_MAP.get(raw.lower().replace(" ", "_"), raw.replace("_", " ").title())


def _parse_addrs(value: str) -> list[str]:
    if not value:
        return []
    # strip display names, keep bare addresses
    addrs = re.findall(r"[\w.+-]+@[\w.-]+", value)
    return addrs[:20]  # cap to avoid absurdly long lists


def _parse_raw(raw: str) -> dict | None:
    try:
        msg = email.message_from_string(raw)
    except Exception:
        return None

    body_parts = []
    if msg.is_multipart():
        for part in msg.walk():
            if part.get_content_type() == "text/plain":
                try:
                    body_parts.append(part.get_payload(decode=True).decode("utf-8", errors="replace"))
                except Exception:
                    pass
    else:
        try:
            payload = msg.get_payload(decode=True)
            body_parts.append(payload.decode("utf-8", errors="replace") if payload else (msg.get_payload() or ""))
        except Exception:
            body_parts.append(str(msg.get_payload() or ""))

    body = "\n".join(body_parts).strip()
    if not body:
        return None

    return {
        "message_id": (msg.get("Message-ID") or "").strip(),
        "from_addr": (msg.get("From") or "").strip(),
        "to_addrs": json.dumps(_parse_addrs(msg.get("To") or "")),
        "cc_addrs": json.dumps(_parse_addrs(msg.get("Cc") or "")),
        "subject": (msg.get("Subject") or "(no subject)").strip(),
        "date": (msg.get("Date") or "").strip(),
        "body": body[:8000],  # cap body length
        "thread_id": (msg.get("In-Reply-To") or msg.get("Message-ID") or "").strip(),
    }


def _count_employees(csv_path: Path) -> dict[str, int]:
    counts: dict[str, int] = defaultdict(int)
    with open(csv_path, encoding="utf-8", errors="replace") as f:
        reader = csv.reader(f)
        next(reader)  # header
        for row in reader:
            if not row:
                continue
            parts = row[0].split("/")
            if parts:
                counts[parts[0]] += 1
    return counts


def run():
    if not CSV_PATH.exists():
        print(f"✗ {CSV_PATH} not found — run: .venv/bin/kaggle datasets download -d wcukierski/enron-email-dataset --unzip -p data/enron")
        return

    init_db()
    conn = get_connection()
    conn.execute("DELETE FROM mail_messages")
    conn.execute("DELETE FROM mail_folders")
    conn.commit()

    print("Counting messages per employee …")
    counts = _count_employees(CSV_PATH)
    top = sorted(counts, key=counts.__getitem__, reverse=True)[:TOP_EMPLOYEES]
    print(f"Top {TOP_EMPLOYEES} employees: {top}")

    # buckets[employee][folder_path] = [rows…]
    buckets: dict[str, dict[str, list]] = {e: defaultdict(list) for e in top}

    print("Scanning CSV (this takes ~30 s for 500 k rows) …")
    with open(CSV_PATH, encoding="utf-8", errors="replace") as f:
        reader = csv.reader(f)
        next(reader)
        for row in reader:
            if len(row) < 2:
                continue
            file_path, raw = row[0], row[1]
            parts = file_path.split("/")
            if len(parts) < 2:
                continue
            employee = parts[0]
            if employee not in buckets:
                continue
            folder_raw = parts[1] if len(parts) > 1 else "inbox"
            if len(buckets[employee][folder_raw]) < MAX_PER_FOLDER:
                buckets[employee][folder_raw].append(raw)

    rng = random.Random(SEED)
    folder_rows: list[tuple] = []
    message_rows: list[tuple] = []

    for employee, folders in buckets.items():
        mailbox = employee.replace("-", ".")  # "skilling-j" → "skilling.j"
        for folder_raw, raws in folders.items():
            if not raws:
                continue
            folder_id = str(uuid.uuid4())
            full_path = f"{employee}/{folder_raw}"
            folder_name = _norm_folder(folder_raw)
            folder_rows.append((folder_id, mailbox, folder_name, full_path))

            rng.shuffle(raws)
            unread_cutoff = int(len(raws) * UNREAD_RATIO)
            for i, raw in enumerate(raws):
                parsed = _parse_raw(raw)
                if not parsed:
                    continue
                is_read = 0 if i < unread_cutoff else 1
                message_rows.append((
                    str(uuid.uuid4()),
                    parsed["message_id"],
                    folder_id,
                    parsed["from_addr"],
                    parsed["to_addrs"],
                    parsed["cc_addrs"],
                    parsed["subject"],
                    parsed["date"],
                    parsed["body"],
                    is_read,
                    parsed["thread_id"],
                ))

    conn.executemany(
        "INSERT OR IGNORE INTO mail_folders VALUES (?,?,?,?)",
        folder_rows,
    )
    conn.executemany(
        "INSERT OR IGNORE INTO mail_messages VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        message_rows,
    )
    conn.commit()

    n_folders = conn.execute("SELECT COUNT(*) FROM mail_folders").fetchone()[0]
    n_messages = conn.execute("SELECT COUNT(*) FROM mail_messages").fetchone()[0]
    n_unread = conn.execute("SELECT COUNT(*) FROM mail_messages WHERE is_read=0").fetchone()[0]
    conn.close()

    print(f"\n✓ Ingested {n_messages} messages across {n_folders} folders ({n_unread} unread)")


if __name__ == "__main__":
    run()
