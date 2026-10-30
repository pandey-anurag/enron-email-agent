"""Walks /data/, parses each file, stores metadata + parsed text in files table."""
import json
import re
import uuid
from pathlib import Path

from db.database import get_connection
from api.parsers import pdf, excel, email_parser, chat, pptx_parser

DATA_DIR = Path("data")

PARSERS = {
    ".pdf": lambda p: pdf.parse_pdf(p),
    ".xlsx": lambda p: excel.parse_excel(p),
    ".xls": lambda p: excel.parse_excel(p),
    ".pptx": lambda p: pptx_parser.parse_pptx(p),
    ".csv": lambda p: Path(p).read_text(errors="replace")[:50_000],
    ".eml": lambda p: _parse_email_text(p),
    ".json": lambda p: _parse_chat_text(p),
    ".txt": lambda p: Path(p).read_text(errors="replace"),
}


def _parse_email_text(path: str) -> str:
    e = email_parser.parse_email(path)
    return f"Subject: {e.subject}\nFrom: {e.sender}\nTo: {', '.join(e.recipients)}\nDate: {e.date}\n\n{e.body}"


def _parse_chat_text(path: str) -> str:
    c = chat.parse_chat(path)
    lines = [f"Topic: {c.topic}", f"Participants: {', '.join(c.participants)}"]
    for m in c.messages:
        sender = m.get("sender", m.get("from", m.get("role", "unknown")))
        text = m.get("text", m.get("utterance", m.get("content", "")))
        lines.append(f"{sender}: {text}")
    return "\n".join(lines)


def index_file(path: Path) -> str | None:
    suffix = path.suffix.lower()
    if suffix not in PARSERS or path.name.startswith("."):
        return None

    try:
        parsed_text = PARSERS[suffix](str(path))
    except Exception as e:
        print(f"  ⚠ Could not parse {path.name}: {e}")
        parsed_text = ""

    conn = get_connection()
    existing = conn.execute("SELECT id FROM files WHERE path = ?", (str(path),)).fetchone()
    file_id = existing["id"] if existing else str(uuid.uuid4())
    conn.execute(
        "INSERT OR REPLACE INTO files (id, name, type, path, size_bytes, parsed_text) VALUES (?,?,?,?,?,?)",
        (file_id, path.name, suffix.lstrip("."), str(path), path.stat().st_size, parsed_text),
    )
    conn.commit()

    if suffix == ".eml":
        try:
            e = email_parser.parse_email(str(path))
            order_ids = re.findall(r"#?(\d{4,6})", e.subject + " " + e.body)
            conn.execute("DELETE FROM email_index WHERE file_id = ?", (file_id,))
            conn.execute(
                "INSERT OR IGNORE INTO email_index VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    str(uuid.uuid4()), file_id, e.sender,
                    json.dumps(e.recipients), e.subject, e.date,
                    e.thread_id, json.dumps(order_ids[:5]), json.dumps([]),
                ),
            )
            conn.commit()
        except Exception:
            pass

    if suffix == ".json":
        try:
            c = chat.parse_chat(str(path))
            dates = [m.get("timestamp", "") for m in c.messages if m.get("timestamp")]
            conn.execute("DELETE FROM chat_threads WHERE file_id = ?", (file_id,))
            conn.execute(
                "INSERT OR IGNORE INTO chat_threads VALUES (?,?,?,?,?,?,?)",
                (
                    str(uuid.uuid4()), file_id,
                    json.dumps(c.participants), c.topic,
                    len(c.messages),
                    min(dates, default=""), max(dates, default=""),
                ),
            )
            conn.commit()
        except Exception:
            pass

    conn.close()
    return file_id


def index_all():
    total = 0
    for path in DATA_DIR.rglob("*"):
        if path.is_file():
            fid = index_file(path)
            if fid:
                total += 1
    print(f"✓ Indexed {total} files into metadata.db")


if __name__ == "__main__":
    index_all()
