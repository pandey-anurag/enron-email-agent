"""Mail server API — backed by Enron corpus in mail_folders / mail_messages."""
import json
import struct

import sqlite_vec
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from db.database import get_connection

EMBED_DIMS = 768


def _get_vec_connection():
    conn = get_connection()
    conn.enable_load_extension(True)
    sqlite_vec.load(conn)
    conn.enable_load_extension(False)
    return conn


def _serialize(v: list[float]) -> bytes:
    return struct.pack(f"{len(v)}f", *v)

router = APIRouter()


def _json_list(value: str | None) -> list[str]:
    try:
        result = json.loads(value or "[]")
        return result if isinstance(result, list) else []
    except Exception:
        return []


# ---------------------------------------------------------------------------
# Folders
# ---------------------------------------------------------------------------

@router.get("/messages")
def list_all_messages(
    limit: int = Query(default=100, le=500),
    offset: int = 0,
    unread_only: bool = False,
):
    """List messages across all folders with folder name included."""
    conn = get_connection()
    where = "WHERE is_read = 0" if unread_only else ""
    rows = conn.execute(
        f"""
        SELECT m.id, m.from_addr, m.to_addrs, m.subject, m.date, m.is_read,
               f.name AS folder_name, f.mailbox
        FROM mail_messages m
        JOIN mail_folders f ON m.folder_id = f.id
        {where}
        ORDER BY m.date DESC
        LIMIT ? OFFSET ?
        """,
        (limit, offset),
    ).fetchall()
    conn.close()
    result = []
    for r in rows:
        item = dict(r)
        item["to_addrs"] = _json_list(item["to_addrs"])
        result.append(item)
    return result


@router.get("/folders")
def list_folders():
    """List all mail folders with unread and total message counts."""
    conn = get_connection()
    rows = conn.execute(
        """
        SELECT f.id, f.mailbox, f.name, f.full_path,
               COUNT(m.id)              AS total,
               SUM(CASE WHEN m.is_read = 0 THEN 1 ELSE 0 END) AS unread
        FROM mail_folders f
        LEFT JOIN mail_messages m ON m.folder_id = f.id
        GROUP BY f.id
        ORDER BY f.mailbox, f.name
        """
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# Messages in a folder
# ---------------------------------------------------------------------------

@router.get("/folders/{folder_id}/messages")
def list_messages(
    folder_id: str,
    limit: int = Query(default=20, le=100),
    offset: int = 0,
    unread_only: bool = False,
):
    """List message headers in a folder. Does not return body."""
    conn = get_connection()
    folder = conn.execute(
        "SELECT id FROM mail_folders WHERE id = ?", (folder_id,)
    ).fetchone()
    if not folder:
        raise HTTPException(status_code=404, detail="Folder not found")

    where = "WHERE folder_id = ?" + (" AND is_read = 0" if unread_only else "")
    rows = conn.execute(
        f"SELECT id, from_addr, to_addrs, subject, date, is_read, thread_id "
        f"FROM mail_messages {where} ORDER BY date DESC LIMIT ? OFFSET ?",
        (folder_id, limit, offset),
    ).fetchall()
    conn.close()

    result = []
    for r in rows:
        item = dict(r)
        item["to_addrs"] = _json_list(item["to_addrs"])
        result.append(item)
    return result


# ---------------------------------------------------------------------------
# Single message
# ---------------------------------------------------------------------------

def _fts5_query(q: str) -> str:
    """Strip FTS5 special chars so agent free-text queries don't cause syntax errors."""
    import re
    return re.sub(r'["\(\)\*\+\-\^:\@~&]', ' ', q).strip()


@router.get("/messages/search")
def search_messages(q: str = Query(..., min_length=1), folder_id: str = None):
    """Full-text search via FTS5 across subject, body, and sender."""
    fts_q = _fts5_query(q)
    if not fts_q:
        return []

    conn = get_connection()

    resolved_folder_id = None
    if folder_id:
        row = conn.execute(
            "SELECT id FROM mail_folders WHERE id = ? OR full_path = ?",
            (folder_id, folder_id),
        ).fetchone()
        resolved_folder_id = row["id"] if row else None

    folder_clause = "AND m.folder_id = ?" if resolved_folder_id else ""
    params: list = [fts_q]
    if resolved_folder_id:
        params.append(resolved_folder_id)

    rows = conn.execute(
        f"""
        SELECT m.id, m.from_addr, m.subject, m.date, m.is_read
        FROM mail_messages_fts
        JOIN mail_messages m ON mail_messages_fts.rowid = m.rowid
        WHERE mail_messages_fts MATCH ?
        {folder_clause}
        ORDER BY mail_messages_fts.rank
        LIMIT 20
        """,
        params,
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


@router.get("/messages/search/semantic")
def search_messages_semantic(q: str = Query(..., min_length=1), limit: int = Query(default=10, le=20)):
    """Semantic search via vector embeddings (nomic-embed-text). Returns messages
    ranked by cosine similarity to the query — useful when exact keywords are unknown."""
    import ollama
    resp = ollama.embed(model="nomic-embed-text", input=q[:2048])
    query_vec = _serialize(resp["embeddings"][0])

    conn = _get_vec_connection()
    rows = conn.execute(
        """
        SELECT m.id, m.from_addr, m.subject, m.date, m.is_read, v.distance
        FROM mail_messages_vec v
        JOIN mail_messages m ON v.message_id = m.id
        WHERE v.embedding MATCH ?
          AND k = ?
        ORDER BY v.distance
        """,
        (query_vec, limit),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


@router.get("/messages/by-sender-date")
def messages_by_sender_date(
    from_addr: str = Query(..., description="Partial match on sender address"),
    date_contains: str = Query(..., description="Substring to match in date field, e.g. '12 Jan 2001'"),
    limit: int = Query(default=30, le=100),
):
    """Return emails from a sender on a given date using SQL metadata filter.
    Bypasses vector search — useful for temporal queries where embedding similarity fails.
    Returns full message bodies."""
    conn = get_connection()
    rows = conn.execute(
        """
        SELECT id, from_addr, to_addrs, cc_addrs, subject, date, body
        FROM mail_messages
        WHERE from_addr LIKE ? AND date LIKE ?
        ORDER BY date
        LIMIT ?
        """,
        (f"%{from_addr}%", f"%{date_contains}%", limit),
    ).fetchall()
    conn.close()
    result = []
    for r in rows:
        item = dict(r)
        item["to_addrs"] = _json_list(item.get("to_addrs"))
        item["cc_addrs"] = _json_list(item.get("cc_addrs"))
        result.append(item)
    return result


@router.get("/messages/{message_id}")
def get_message(message_id: str):
    """Get full message content. Automatically marks the message as read."""
    conn = get_connection()
    row = conn.execute(
        """
        SELECT m.*, f.name AS folder_name, f.mailbox
        FROM mail_messages m
        JOIN mail_folders f ON m.folder_id = f.id
        WHERE m.id = ?
        """,
        (message_id,),
    ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Message not found")

    conn.execute(
        "UPDATE mail_messages SET is_read = 1 WHERE id = ?", (message_id,)
    )
    conn.commit()
    conn.close()

    result = dict(row)
    result["to_addrs"] = _json_list(result["to_addrs"])
    result["cc_addrs"] = _json_list(result["cc_addrs"])
    return result


# ---------------------------------------------------------------------------
# Graph — entity search and traversal
# ---------------------------------------------------------------------------

@router.get("/graph/entities")
def graph_find_entity(q: str = Query(..., min_length=1), type: str = None, limit: int = Query(default=5, le=20)):
    """Semantic search over graph entity nodes (persons, orgs, topics).
    Returns the closest matches to the query concept with type, id, and name.
    Optionally filter by type='person'|'org'|'topic'."""
    import ollama as _ollama
    resp = _ollama.embed(model="nomic-embed-text", input=q[:2048])
    qvec = _serialize(resp["embeddings"][0])

    conn = _get_vec_connection()
    results = []

    if type in (None, "topic"):
        rows = conn.execute(
            """
            SELECT t.id, t.label AS name, t.keywords, t.email_count, v.distance
            FROM graph_topics_vec v
            JOIN graph_topics t ON v.topic_id = t.id
            WHERE v.embedding MATCH ? AND k = ?
            ORDER BY v.distance
            """,
            (qvec, limit),
        ).fetchall()
        for r in rows:
            results.append({**dict(r), "type": "topic"})

    if type in (None, "person"):
        rows = conn.execute(
            """
            SELECT p.id, p.email_addr AS name, p.org_id, v.distance
            FROM graph_persons_vec v
            JOIN graph_persons p ON v.person_id = p.id
            WHERE v.embedding MATCH ? AND k = ?
            ORDER BY v.distance
            """,
            (qvec, limit),
        ).fetchall()
        for r in rows:
            results.append({**dict(r), "type": "person"})

    if type in (None, "org"):
        rows = conn.execute(
            """
            SELECT o.id, o.name, o.domain, v.distance
            FROM graph_orgs_vec v
            JOIN graph_orgs o ON v.org_id = o.id
            WHERE v.embedding MATCH ? AND k = ?
            ORDER BY v.distance
            """,
            (qvec, limit),
        ).fetchall()
        for r in rows:
            results.append({**dict(r), "type": "org"})

    conn.close()
    results.sort(key=lambda x: x["distance"])
    return results[:limit]


def _entity_email_ids(conn, entity_id: str) -> list[str]:
    """Return all email IDs linked to an entity (person, topic, or org), capped at 500."""
    rows = conn.execute(
        "SELECT email_id FROM graph_email_person WHERE person_id = ? LIMIT 500",
        (entity_id,),
    ).fetchall()
    if rows:
        return [r["email_id"] for r in rows]

    rows = conn.execute(
        "SELECT email_id FROM graph_email_topic WHERE topic_id = ? LIMIT 500",
        (entity_id,),
    ).fetchall()
    if rows:
        return [r["email_id"] for r in rows]

    rows = conn.execute(
        """
        SELECT DISTINCT ep.email_id
        FROM graph_person_org po
        JOIN graph_email_person ep ON po.person_id = ep.person_id
        WHERE po.org_id = ? AND ep.role = 'from'
        LIMIT 500
        """,
        (entity_id,),
    ).fetchall()
    return [r["email_id"] for r in rows]


@router.get("/graph/entities/{entity_id}/emails")
def graph_entity_emails(
    entity_id: str,
    limit: int = Query(default=10, le=50),
    q: str = None,
):
    """Return email headers for all emails linked to a graph entity (person, org, or topic).
    If q is provided, results are ranked by semantic similarity to q instead of by date."""
    conn = get_connection()
    email_ids = _entity_email_ids(conn, entity_id)
    conn.close()

    if not email_ids:
        return []

    placeholders = ",".join("?" * len(email_ids))

    if q:
        import ollama as _ollama
        resp = _ollama.embed(model="nomic-embed-text", input=q[:2048])
        qvec = _serialize(resp["embeddings"][0])

        conn2 = _get_vec_connection()
        rows = conn2.execute(
            f"""
            SELECT m.id, m.from_addr, m.subject, m.date, m.is_read,
                   vec_distance_cosine(v.embedding, ?) AS distance
            FROM mail_messages m
            JOIN mail_messages_vec v ON v.message_id = m.id
            WHERE m.id IN ({placeholders})
            ORDER BY distance ASC
            LIMIT ?
            """,
            [qvec] + email_ids + [limit],
        ).fetchall()
        conn2.close()
        return [dict(r) for r in rows]

    conn3 = get_connection()
    rows = conn3.execute(
        f"""
        SELECT id, from_addr, subject, date, is_read
        FROM mail_messages
        WHERE id IN ({placeholders})
        ORDER BY date DESC LIMIT ?
        """,
        email_ids + [limit],
    ).fetchall()
    conn3.close()
    return [dict(r) for r in rows]


@router.get("/graph/threads/{message_id}")
def graph_get_thread(message_id: str):
    """Return all emails in the same thread as message_id, grouped by normalized subject.
    Useful for finding reply chains when In-Reply-To headers are missing."""
    conn = get_connection()
    row = conn.execute(
        "SELECT thread_key FROM graph_email_thread WHERE email_id = ?", (message_id,)
    ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Message not found in thread index")

    key = row["thread_key"]
    rows = conn.execute(
        """
        SELECT m.id, m.from_addr, m.to_addrs, m.subject, m.date, m.is_read
        FROM graph_email_thread t
        JOIN mail_messages m ON t.email_id = m.id
        WHERE t.thread_key = ?
        ORDER BY m.date ASC
        """,
        (key,),
    ).fetchall()
    conn.close()
    result = []
    for r in rows:
        item = dict(r)
        item["to_addrs"] = _json_list(item["to_addrs"])
        result.append(item)
    return result


class ReadStatus(BaseModel):
    is_read: bool


@router.patch("/messages/{message_id}")
def update_message(message_id: str, body: ReadStatus):
    """Update message read status."""
    conn = get_connection()
    affected = conn.execute(
        "UPDATE mail_messages SET is_read = ? WHERE id = ?",
        (1 if body.is_read else 0, message_id),
    ).rowcount
    conn.commit()
    conn.close()
    if not affected:
        raise HTTPException(status_code=404, detail="Message not found")
    return {"ok": True, "is_read": body.is_read}
