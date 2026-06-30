"""
Build the email graph: FAISS index (vector search) + NetworkX graph (traversal).

Nodes
-----
  Person  — one node per unique email address
  Email   — one node per message

Edges (directed)
-----
  Person  -[SENT]->     Email
  Person  -[RECEIVED]-> Email
  Email   -[IN_THREAD]->Email   (grouped by normalised subject)

Output (written to graph/)
--------------------------
  graph/graph.pkl      — NetworkX DiGraph (pickled)
  graph/faiss.index    — FAISS IndexFlatIP over normalised email embeddings
  graph/email_ids.json — FAISS row-position -> email node id

Run from seekcurve/:
    PYTHONPATH=. .venv/bin/python3.12 db/build_graph_v2.py
"""
import json
import re
import struct
import time
from pathlib import Path

import faiss
import networkx as nx
import numpy as np
import sqlite3
import sqlite_vec

DB_PATH = Path(__file__).parent.parent / "metadata.db"
GRAPH_DIR = Path(__file__).parent.parent / "graph"
EMBED_DIMS = 768


def _conn():
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    c.enable_load_extension(True)
    sqlite_vec.load(c)
    c.enable_load_extension(False)
    return c


def _deserialize(b: bytes) -> np.ndarray:
    n = len(b) // 4
    return np.array(struct.unpack(f"{n}f", b), dtype=np.float32)


def _normalize_subject(s: str) -> str:
    s = (s or "").strip()
    s = re.sub(r"^(re|fw|fwd|r|f)[\s:\-]+", "", s, flags=re.IGNORECASE).strip()
    return s.lower()


def _parse_addrs(raw: str) -> list[str]:
    try:
        result = json.loads(raw or "[]")
        return [a.lower().strip() for a in result if a]
    except Exception:
        return []


def build(graph_dir: Path = GRAPH_DIR) -> None:
    graph_dir.mkdir(exist_ok=True)
    conn = _conn()
    t0 = time.time()

    # ------------------------------------------------------------------
    # 1. Load all messages + embeddings
    # ------------------------------------------------------------------
    print("Loading messages and embeddings...")
    rows = conn.execute(
        """
        SELECT m.id, m.from_addr, m.to_addrs, m.cc_addrs,
               m.subject, m.date, m.body, m.folder_id,
               v.embedding
        FROM mail_messages m
        JOIN mail_messages_vec v ON v.message_id = m.id
        """
    ).fetchall()
    print(f"  {len(rows)} messages loaded")

    # ------------------------------------------------------------------
    # 2. Build NetworkX graph
    # ------------------------------------------------------------------
    print("Building graph...")
    G = nx.DiGraph()

    person_ids: dict[str, str] = {}   # email_addr -> node_id (same as addr)

    def ensure_person(addr: str) -> str:
        addr = addr.lower().strip()
        if addr not in person_ids:
            person_ids[addr] = addr
            G.add_node(addr, node_type="person", email_addr=addr, label=addr)
        return addr

    embeddings: list[np.ndarray] = []
    faiss_ids: list[str] = []          # faiss row -> email node id

    thread_groups: dict[str, list[str]] = {}

    for row in rows:
        eid = row["id"]
        from_addr = (row["from_addr"] or "").lower().strip()
        to_addrs  = _parse_addrs(row["to_addrs"])
        cc_addrs  = _parse_addrs(row["cc_addrs"])

        # Email node
        G.add_node(
            eid,
            node_type  = "email",
            id         = eid,
            from_addr  = from_addr,
            to_addrs   = to_addrs,
            cc_addrs   = cc_addrs,
            subject    = row["subject"] or "",
            date       = row["date"] or "",
            body       = row["body"] or "",
            folder_id  = row["folder_id"] or "",
        )

        # Person edges
        if from_addr:
            pid = ensure_person(from_addr)
            G.add_edge(pid, eid, edge_type="SENT")

        for addr in to_addrs:
            pid = ensure_person(addr)
            G.add_edge(pid, eid, edge_type="RECEIVED")

        for addr in cc_addrs:
            pid = ensure_person(addr)
            G.add_edge(pid, eid, edge_type="RECEIVED")

        # Thread grouping
        key = _normalize_subject(row["subject"])
        thread_groups.setdefault(key, []).append(eid)

        # Collect embedding
        emb = _deserialize(row["embedding"])
        embeddings.append(emb)
        faiss_ids.append(eid)

    # Thread edges
    thread_edge_count = 0
    for key, ids in thread_groups.items():
        if len(ids) < 2:
            continue
        for i, eid in enumerate(ids):
            G.nodes[eid]["thread_key"] = key
            for other in ids:
                if other != eid:
                    G.add_edge(eid, other, edge_type="IN_THREAD")
                    thread_edge_count += 1

    print(f"  person nodes : {len(person_ids)}")
    print(f"  email  nodes : {len(rows)}")
    print(f"  thread edges : {thread_edge_count}")
    print(f"  total  edges : {G.number_of_edges()}")

    # ------------------------------------------------------------------
    # 3. FAISS index (inner-product on L2-normalised vectors == cosine)
    # ------------------------------------------------------------------
    print("Building FAISS index...")
    matrix = np.vstack(embeddings).astype(np.float32)
    faiss.normalize_L2(matrix)

    index = faiss.IndexFlatIP(EMBED_DIMS)
    index.add(matrix)
    print(f"  indexed {index.ntotal} email vectors")

    # ------------------------------------------------------------------
    # 4. Persist
    # ------------------------------------------------------------------
    print("Saving...")
    faiss.write_index(index, str(graph_dir / "faiss.index"))

    with open(graph_dir / "email_ids.json", "w") as f:
        json.dump(faiss_ids, f)

    # nx.node_link_data produces a plain JSON-serialisable dict — no pickle needed.
    graph_data = nx.node_link_data(G, edges="edges")
    with open(graph_dir / "graph.json", "w") as f:
        json.dump(graph_data, f, separators=(",", ":"))

    conn.close()
    print(f"\nDone in {time.time() - t0:.1f}s")
    print(f"  graph/faiss.index   — {(graph_dir / 'faiss.index').stat().st_size // 1024} KB")
    print(f"  graph/graph.json    — {(graph_dir / 'graph.json').stat().st_size // 1024} KB")
    print(f"  graph/email_ids.json")


if __name__ == "__main__":
    build()
