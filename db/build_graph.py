"""
Build the graph layer over the Enron email corpus.

Three passes:
  1. Structural: persons, orgs, and threads from email headers
  2. Topics: k-means clustering on existing mail_messages_vec embeddings
  3. Embeddings: mean embedding per person and org

Run from seekcurve/:
    PYTHONPATH=. .venv/bin/python db/build_graph.py
"""
import json
import re
import struct
import time
import uuid
from collections import defaultdict
from pathlib import Path

import numpy as np
import sqlite3
import sqlite_vec
from sklearn.cluster import KMeans
from sklearn.preprocessing import normalize

DB_PATH = Path(__file__).parent.parent / "metadata.db"
EMBED_DIMS = 768
N_TOPICS = 25

STOPWORDS = {
    "the", "a", "an", "and", "or", "but", "in", "on", "at", "to", "for",
    "of", "with", "is", "are", "was", "be", "have", "had", "has", "that",
    "this", "it", "i", "you", "we", "they", "he", "she", "re", "fw", "fwd",
    "enron", "from", "subject", "email", "message", "please", "will",
    "would", "can", "could", "should", "may", "might", "do", "did",
    "not", "no", "yes", "hi", "dear", "thank", "thanks", "please",
    "attached", "attachment", "see", "also", "here", "there", "any",
    "all", "some", "one", "two", "three", "as", "if", "by", "your",
    "our", "their", "my", "me", "us", "him", "her", "them", "its",
    "get", "got", "let", "know", "need", "just", "like", "time",
}

# Known domain → org name mappings (supplement automatic inference)
ORG_DOMAINS = {
    "sullcrom.com": "Sullivan & Cromwell",
    "lacimagroup.com": "Lacima Group",
    "enron.com": "Enron",
    "aol.com": "AOL",
    "hotmail.com": "Hotmail",
    "yahoo.com": "Yahoo",
    "gmail.com": "Gmail",
    "rice.edu": "Rice University",
    "wharton.upenn.edu": "Wharton / UPenn",
    "cmu.edu": "Carnegie Mellon University",
    "ect.enron.com": "Enron",
    "enron.net": "Enron",
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.enable_load_extension(True)
    sqlite_vec.load(conn)
    conn.enable_load_extension(False)
    return conn


def _serialize(v: np.ndarray) -> bytes:
    arr = np.array(v, dtype=np.float32)
    return struct.pack(f"{len(arr)}f", *arr)


def _deserialize(b: bytes) -> np.ndarray:
    n = len(b) // 4
    return np.array(struct.unpack(f"{n}f", b), dtype=np.float32)


def _norm(v: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(v)
    return v / n if n > 0 else v


def _normalize_subject(subject: str) -> str:
    """Strip Re:/Fwd: prefixes and normalize for thread grouping."""
    s = (subject or "").strip()
    s = re.sub(r'^(re|fw|fwd|r|f)[\s:\-]+', '', s, flags=re.IGNORECASE).strip()
    return s.lower()


def _domain_from_addr(addr: str) -> str | None:
    if addr and "@" in addr:
        return addr.split("@")[-1].lower().strip()
    return None


def _org_name(domain: str) -> str:
    if domain in ORG_DOMAINS:
        return ORG_DOMAINS[domain]
    parts = domain.split(".")
    return parts[-2].title() if len(parts) >= 2 else domain.title()


# ---------------------------------------------------------------------------
# Schema creation
# ---------------------------------------------------------------------------

def _create_schema(conn: sqlite3.Connection) -> None:
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS graph_orgs (
            id      TEXT PRIMARY KEY,
            name    TEXT NOT NULL,
            domain  TEXT UNIQUE
        );

        CREATE TABLE IF NOT EXISTS graph_persons (
            id           TEXT PRIMARY KEY,
            email_addr   TEXT UNIQUE NOT NULL,
            display_name TEXT,
            org_id       TEXT REFERENCES graph_orgs(id)
        );

        CREATE TABLE IF NOT EXISTS graph_topics (
            id          TEXT PRIMARY KEY,
            label       TEXT NOT NULL,
            keywords    TEXT NOT NULL,
            email_count INTEGER
        );

        CREATE TABLE IF NOT EXISTS graph_email_person (
            email_id  TEXT NOT NULL REFERENCES mail_messages(id),
            person_id TEXT NOT NULL REFERENCES graph_persons(id),
            role      TEXT NOT NULL,
            PRIMARY KEY (email_id, person_id, role)
        );

        CREATE TABLE IF NOT EXISTS graph_email_topic (
            email_id TEXT NOT NULL REFERENCES mail_messages(id),
            topic_id TEXT NOT NULL REFERENCES graph_topics(id),
            score    REAL NOT NULL,
            PRIMARY KEY (email_id, topic_id)
        );

        CREATE TABLE IF NOT EXISTS graph_email_thread (
            email_id    TEXT PRIMARY KEY REFERENCES mail_messages(id),
            thread_key  TEXT NOT NULL,
            thread_size INTEGER NOT NULL DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS graph_person_org (
            person_id  TEXT REFERENCES graph_persons(id),
            org_id     TEXT REFERENCES graph_orgs(id),
            confidence REAL NOT NULL DEFAULT 1.0,
            PRIMARY KEY (person_id, org_id)
        );

        CREATE INDEX IF NOT EXISTS idx_gep_person   ON graph_email_person(person_id);
        CREATE INDEX IF NOT EXISTS idx_gep_email    ON graph_email_person(email_id);
        CREATE INDEX IF NOT EXISTS idx_get_topic    ON graph_email_topic(topic_id);
        CREATE INDEX IF NOT EXISTS idx_geth_key     ON graph_email_thread(thread_key);
    """)

    for ddl in [
        f"CREATE VIRTUAL TABLE IF NOT EXISTS graph_persons_vec USING vec0(person_id TEXT PRIMARY KEY, embedding float[{EMBED_DIMS}])",
        f"CREATE VIRTUAL TABLE IF NOT EXISTS graph_orgs_vec    USING vec0(org_id     TEXT PRIMARY KEY, embedding float[{EMBED_DIMS}])",
        f"CREATE VIRTUAL TABLE IF NOT EXISTS graph_topics_vec  USING vec0(topic_id   TEXT PRIMARY KEY, embedding float[{EMBED_DIMS}])",
    ]:
        try:
            conn.execute(ddl)
        except Exception as e:
            if "already exists" not in str(e).lower():
                raise

    conn.commit()


# ---------------------------------------------------------------------------
# Pass 1 — Structural extraction
# ---------------------------------------------------------------------------

def _pass1_structural(conn: sqlite3.Connection) -> None:
    print("\n─── Pass 1: Structural extraction ──────────────────────────")

    for t in ["graph_email_person", "graph_person_org", "graph_email_thread",
              "graph_persons", "graph_orgs"]:
        conn.execute(f"DELETE FROM {t}")
    conn.commit()

    emails = conn.execute(
        "SELECT id, from_addr, to_addrs, cc_addrs, subject FROM mail_messages"
    ).fetchall()

    org_map: dict[str, str] = {}    # domain → org_id
    person_map: dict[str, str] = {} # email_addr → person_id

    def ensure_org(domain: str | None) -> str | None:
        if not domain:
            return None
        if domain in org_map:
            return org_map[domain]
        name = _org_name(domain)
        oid = str(uuid.uuid4())
        conn.execute(
            "INSERT OR IGNORE INTO graph_orgs(id, name, domain) VALUES (?, ?, ?)",
            (oid, name, domain),
        )
        row = conn.execute("SELECT id FROM graph_orgs WHERE domain = ?", (domain,)).fetchone()
        org_map[domain] = row["id"]
        return org_map[domain]

    def ensure_person(addr: str | None) -> str | None:
        if not addr:
            return None
        addr = addr.lower().strip()
        if addr in person_map:
            return person_map[addr]
        domain = _domain_from_addr(addr)
        org_id = ensure_org(domain)
        pid = str(uuid.uuid4())
        conn.execute(
            "INSERT OR IGNORE INTO graph_persons(id, email_addr, org_id) VALUES (?, ?, ?)",
            (pid, addr, org_id),
        )
        row = conn.execute("SELECT id FROM graph_persons WHERE email_addr = ?", (addr,)).fetchone()
        pid = row["id"]
        person_map[addr] = pid
        if org_id:
            conn.execute(
                "INSERT OR IGNORE INTO graph_person_org(person_id, org_id, confidence) VALUES (?, ?, 1.0)",
                (pid, org_id),
            )
        return pid

    # Thread grouping by normalized subject
    thread_groups: dict[str, list[str]] = defaultdict(list)
    for em in emails:
        key = _normalize_subject(em["subject"])
        thread_groups[key].append(em["id"])

    thread_rows = []
    for key, ids in thread_groups.items():
        size = len(ids)
        for eid in ids:
            thread_rows.append((eid, key, size))
    conn.executemany(
        "INSERT OR REPLACE INTO graph_email_thread(email_id, thread_key, thread_size) VALUES (?, ?, ?)",
        thread_rows,
    )

    # Email–person edges
    ep_rows = []
    for em in emails:
        eid = em["id"]
        from_pid = ensure_person(em["from_addr"])
        if from_pid:
            ep_rows.append((eid, from_pid, "from"))
        for addr in json.loads(em["to_addrs"] or "[]"):
            pid = ensure_person(addr)
            if pid:
                ep_rows.append((eid, pid, "to"))
        for addr in json.loads(em["cc_addrs"] or "[]"):
            pid = ensure_person(addr)
            if pid:
                ep_rows.append((eid, pid, "cc"))

    conn.executemany(
        "INSERT OR IGNORE INTO graph_email_person(email_id, person_id, role) VALUES (?, ?, ?)",
        ep_rows,
    )
    conn.commit()

    print(f"  persons: {conn.execute('SELECT COUNT(*) FROM graph_persons').fetchone()[0]}")
    print(f"  orgs:    {conn.execute('SELECT COUNT(*) FROM graph_orgs').fetchone()[0]}")
    print(f"  threads: {conn.execute('SELECT COUNT(DISTINCT thread_key) FROM graph_email_thread').fetchone()[0]}")
    print(f"  ep edges: {conn.execute('SELECT COUNT(*) FROM graph_email_person').fetchone()[0]}")


# ---------------------------------------------------------------------------
# Pass 2 — Topic clustering
# ---------------------------------------------------------------------------

def _pass2_topics(conn: sqlite3.Connection, n_topics: int = N_TOPICS) -> None:
    print(f"\n─── Pass 2: Topic clustering (k={n_topics}) ─────────────────")

    for t in ["graph_email_topic", "graph_topics"]:
        conn.execute(f"DELETE FROM {t}")
    try:
        conn.execute("DELETE FROM graph_topics_vec")
    except Exception:
        pass
    conn.commit()

    rows = conn.execute(
        "SELECT v.message_id, v.embedding, m.subject "
        "FROM mail_messages_vec v JOIN mail_messages m ON v.message_id = m.id"
    ).fetchall()

    ids = [r["message_id"] for r in rows]
    subjects = [r["subject"] or "" for r in rows]
    embeddings = np.array([_deserialize(r["embedding"]) for r in rows], dtype=np.float32)
    emb_norm = normalize(embeddings)

    print(f"  Loaded {len(ids)} embeddings, running k-means...")
    t0 = time.time()
    km = KMeans(n_clusters=n_topics, random_state=42, n_init=10, max_iter=300)
    labels = km.fit_predict(emb_norm)
    centroids = km.cluster_centers_
    print(f"  Done in {time.time()-t0:.1f}s")

    topic_ids: list[str] = []
    for k in range(n_topics):
        cluster_idx = np.where(labels == k)[0]
        word_counts: dict[str, int] = defaultdict(int)
        for i in cluster_idx:
            for word in re.findall(r'\b[a-zA-Z]{3,}\b', subjects[i].lower()):
                if word not in STOPWORDS:
                    word_counts[word] += 1
        top_words = [w for w, _ in sorted(word_counts.items(), key=lambda x: -x[1])[:6]]
        label = " / ".join(top_words[:4]) if top_words else f"topic_{k}"
        tid = str(uuid.uuid4())
        topic_ids.append(tid)

        conn.execute(
            "INSERT INTO graph_topics(id, label, keywords, email_count) VALUES (?, ?, ?, ?)",
            (tid, label, json.dumps(top_words), int(len(cluster_idx))),
        )
        centroid_norm = _norm(centroids[k])
        conn.execute(
            "INSERT INTO graph_topics_vec(topic_id, embedding) VALUES (?, ?)",
            (tid, _serialize(centroid_norm)),
        )
        print(f"  Topic {k+1:2d}: {label!r}  ({len(cluster_idx)} emails)")

    conn.commit()

    et_rows = []
    for i, (eid, label_k) in enumerate(zip(ids, labels)):
        score = float(np.dot(emb_norm[i], _norm(centroids[label_k])))
        et_rows.append((eid, topic_ids[int(label_k)], score))
    conn.executemany(
        "INSERT OR IGNORE INTO graph_email_topic(email_id, topic_id, score) VALUES (?, ?, ?)",
        et_rows,
    )
    conn.commit()
    print(f"  Linked {len(et_rows)} email-topic edges")


# ---------------------------------------------------------------------------
# Pass 3 — Entity embeddings
# ---------------------------------------------------------------------------

def _pass3_embeddings(conn: sqlite3.Connection) -> None:
    print("\n─── Pass 3: Entity embeddings ───────────────────────────────")

    for t in ["graph_persons_vec", "graph_orgs_vec"]:
        try:
            conn.execute(f"DELETE FROM {t}")
        except Exception:
            pass
    conn.commit()

    # Person = mean of emails they sent
    persons = conn.execute("SELECT id FROM graph_persons").fetchall()
    pv_rows = []
    for p in persons:
        emb_rows = conn.execute(
            """
            SELECT v.embedding
            FROM graph_email_person ep
            JOIN mail_messages_vec v ON ep.email_id = v.message_id
            WHERE ep.person_id = ? AND ep.role = 'from'
            """,
            (p["id"],),
        ).fetchall()
        if not emb_rows:
            continue
        embs = np.array([_deserialize(r["embedding"]) for r in emb_rows], dtype=np.float32)
        pv_rows.append((p["id"], _serialize(_norm(embs.mean(axis=0)))))
    conn.executemany(
        "INSERT INTO graph_persons_vec(person_id, embedding) VALUES (?, ?)", pv_rows
    )
    conn.commit()

    # Org = mean of their persons' embeddings
    orgs = conn.execute("SELECT id FROM graph_orgs").fetchall()
    ov_rows = []
    for o in orgs:
        emb_rows = conn.execute(
            """
            SELECT pv.embedding
            FROM graph_person_org po
            JOIN graph_persons_vec pv ON po.person_id = pv.person_id
            WHERE po.org_id = ?
            """,
            (o["id"],),
        ).fetchall()
        if not emb_rows:
            continue
        embs = np.array([_deserialize(r["embedding"]) for r in emb_rows], dtype=np.float32)
        ov_rows.append((o["id"], _serialize(_norm(embs.mean(axis=0)))))
    conn.executemany(
        "INSERT INTO graph_orgs_vec(org_id, embedding) VALUES (?, ?)", ov_rows
    )
    conn.commit()

    print(f"  Person embeddings: {len(pv_rows)}")
    print(f"  Org embeddings:    {len(ov_rows)}")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main() -> None:
    conn = _get_conn()
    t0 = time.time()
    print("Building graph layer over Enron email corpus...")
    _create_schema(conn)
    _pass1_structural(conn)
    _pass2_topics(conn)
    _pass3_embeddings(conn)
    print(f"\nDone in {time.time()-t0:.1f}s")
    conn.close()


if __name__ == "__main__":
    main()
