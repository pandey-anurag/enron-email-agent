"""
Rebuild FAISS index with cleaner embeddings:

  1. Strip reply/forward chains — embed only what the sender wrote in THIS email.
     If the author wrote < 60 meaningful chars ("FYI", "See below"), include the
     first forwarded layer too since that is the actual content.

  2. Embed structured document: from + to + date + subject + stripped body.
     Uses nomic-embed-text with "search_document:" prefix (pairs with
     "search_query:" used at query time in graph.py).

Output:
  graph/faiss_v3.index      — new FAISS index
  graph/email_ids_v3.json   — FAISS row -> email id

Run from seekcurve/:
    PYTHONPATH=. .venv/bin/python3.12 db/build_index_v3.py
"""
import json
import re
import sqlite3
import time
from pathlib import Path

import faiss
import numpy as np
import ollama

DB_PATH = Path(__file__).parent.parent / "metadata.db"
GRAPH_DIR = Path(__file__).parent.parent / "graph"
EMBED_DIMS = 768

# ---------------------------------------------------------------------------
# Chain stripping
# ---------------------------------------------------------------------------

_CHAIN_RE = re.compile(
    r"""
    (-{10,}\s*Forwarded\s+by)           # Lotus Notes forwarding header
    | (-{5,}Original\s+Message-{5,})     # Outlook original message
    | (^From:\s+.+\nSent:\s+)            # Outlook inline forward header
    """,
    re.IGNORECASE | re.MULTILINE | re.VERBOSE,
)


def strip_chain(body: str) -> str:
    m = _CHAIN_RE.search(body)
    if not m:
        return body.strip()
    core = body[: m.start()].strip()
    if len(re.sub(r"[^a-zA-Z0-9]", "", core)) < 60:
        # Author wrote almost nothing — include the chain content
        return body.strip()
    return core


# ---------------------------------------------------------------------------
# Embedding
# ---------------------------------------------------------------------------


def embed_doc(text: str) -> np.ndarray:
    prefixed = f"search_document: {text}"[:2048]
    resp = ollama.embed(model="nomic-embed-text", input=prefixed)
    vec = np.array(resp["embeddings"][0], dtype=np.float32)
    norm = np.linalg.norm(vec)
    if norm > 0:
        vec /= norm
    return vec


# ---------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------


def build() -> None:
    GRAPH_DIR.mkdir(exist_ok=True)

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT id, from_addr, to_addrs, subject, date, body FROM mail_messages"
    ).fetchall()
    conn.close()

    total = len(rows)
    print(f"Embedding {total} emails (nomic search_document: prefix, chain stripped)\n")

    embeddings: list[np.ndarray] = []
    email_ids: list[str] = []
    t0 = time.time()

    for i, row in enumerate(rows):
        try:
            to_list: list[str] = json.loads(row["to_addrs"] or "[]")
        except Exception:
            to_list = []

        core = strip_chain(row["body"] or "")

        embed_text = (
            f"From: {row['from_addr'] or ''}\n"
            f"To: {', '.join(to_list[:4])}\n"
            f"Date: {row['date'] or ''}\n"
            f"Subject: {row['subject'] or ''}\n\n"
            f"{core[:600]}"
        )

        vec = embed_doc(embed_text)
        embeddings.append(vec)
        email_ids.append(row["id"])

        elapsed = time.time() - t0
        rate = (i + 1) / elapsed
        eta = (total - i - 1) / rate
        print(f"\r  {i+1:>5}/{total}  {rate:.1f}/s  ETA {eta/60:.1f}m", end="", flush=True)

    print()

    print("Building FAISS index...")
    matrix = np.vstack(embeddings).astype(np.float32)
    index = faiss.IndexFlatIP(EMBED_DIMS)
    index.add(matrix)

    out_index = GRAPH_DIR / "faiss_v3.index"
    out_ids = GRAPH_DIR / "email_ids_v3.json"
    faiss.write_index(index, str(out_index))
    out_ids.write_text(json.dumps(email_ids))

    elapsed_total = time.time() - t0
    print(
        f"\nDone in {elapsed_total/60:.1f}m\n"
        f"  {out_index}  ({out_index.stat().st_size // 1024} KB)\n"
        f"  {out_ids}"
    )


if __name__ == "__main__":
    build()
