"""
One-time migration: create the FTS5 index on an existing mail_messages table.

Run from the seekcurve/ directory:
    python db/migrate_fts5.py
"""
import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).parent.parent / "metadata.db"


def main() -> None:
    conn = sqlite3.connect(DB_PATH)

    print("Creating FTS5 virtual table (if not exists)...")
    conn.execute("""
        CREATE VIRTUAL TABLE IF NOT EXISTS mail_messages_fts USING fts5(
            subject, body, from_addr,
            content=mail_messages,
            content_rowid=rowid
        )
    """)

    print("Creating sync triggers (if not exist)...")
    conn.execute("""
        CREATE TRIGGER IF NOT EXISTS mail_messages_ai
        AFTER INSERT ON mail_messages BEGIN
            INSERT INTO mail_messages_fts(rowid, subject, body, from_addr)
            VALUES (new.rowid, new.subject, new.body, new.from_addr);
        END
    """)
    conn.execute("""
        CREATE TRIGGER IF NOT EXISTS mail_messages_ad
        AFTER DELETE ON mail_messages BEGIN
            INSERT INTO mail_messages_fts(mail_messages_fts, rowid, subject, body, from_addr)
            VALUES ('delete', old.rowid, old.subject, old.body, old.from_addr);
        END
    """)
    conn.execute("""
        CREATE TRIGGER IF NOT EXISTS mail_messages_au
        AFTER UPDATE ON mail_messages BEGIN
            INSERT INTO mail_messages_fts(mail_messages_fts, rowid, subject, body, from_addr)
            VALUES ('delete', old.rowid, old.subject, old.body, old.from_addr);
            INSERT INTO mail_messages_fts(rowid, subject, body, from_addr)
            VALUES (new.rowid, new.subject, new.body, new.from_addr);
        END
    """)

    print("Rebuilding FTS5 index from mail_messages...")
    conn.execute("INSERT INTO mail_messages_fts(mail_messages_fts) VALUES('rebuild')")
    conn.commit()

    count = conn.execute("SELECT count(*) FROM mail_messages_fts").fetchone()[0]
    print(f"Done — FTS5 index has {count:,} rows.")
    conn.close()


if __name__ == "__main__":
    main()
