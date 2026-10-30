"""
One-time script: embed all mail_messages with nomic-embed-text and store in sqlite-vec.

Run from seekcurve/:
    python3.12 db/build_embeddings.py

Skips emails that already have an embedding, so safe to re-run.
"""
import sqlite3
import struct
import sys
import time
from pathlib import Path

import ollama
import sqlite_vec

DB_PATH = Path(__file__).parent.parent / "metadata.db"
EMBED_MODEL = "nomic-embed-text"
BATCH = 32  # embeddings per Ollama request
DIMS = 768


def _serialize(v: list[float]) -> bytes:
    return struct.pack(f"{len(v)}f", *v)


def main() -> None:
    conn = sqlite3.connect(DB_PATH)
    conn.enable_load_extension(True)
    sqlite_vec.load(conn)
    conn.enable_load_extension(False)

    conn.execute(f"""
        CREATE VIRTUAL TABLE IF NOT EXISTS mail_messages_vec USING vec0(
            message_id TEXT PRIMARY KEY,
            embedding float[{DIMS}]
        )
    """)
    conn.commit()

    already = {r[0] for r in conn.execute("SELECT message_id FROM mail_messages_vec")}
    rows = conn.execute(
        "SELECT id, subject, body FROM mail_messages ORDER BY rowid"
    ).fetchall()

    to_embed = [(id_, subj, body) for id_, subj, body in rows if id_ not in already]
    total = len(to_embed)
    if total == 0:
        print("All emails already embedded.")
        conn.close()
        return

    print(f"Embedding {total} emails (skipping {len(already)} already done)...")
    t0 = time.time()

    for i in range(0, total, BATCH):
        batch = to_embed[i : i + BATCH]
        texts = [f"{subj or ''}\n\n{body or ''}"[:2048] for _, subj, body in batch]
        ids = [id_ for id_, _, _ in batch]

        resp = ollama.embed(model=EMBED_MODEL, input=texts)
        embeddings = resp["embeddings"]

        conn.executemany(
            "INSERT INTO mail_messages_vec(message_id, embedding) VALUES (?, ?)",
            [(id_, _serialize(emb)) for id_, emb in zip(ids, embeddings)],
        )
        conn.commit()

        done = min(i + BATCH, total)
        elapsed = time.time() - t0
        rate = done / elapsed
        remaining = (total - done) / rate if rate > 0 else 0
        print(f"  {done}/{total}  ({rate:.1f}/s  ~{remaining:.0f}s left)", end="\r")

    print(f"\nDone — {total} embeddings in {time.time()-t0:.1f}s")
    conn.close()


if __name__ == "__main__":
    main()
