"""
Graph API — FAISS vector search + NetworkX graph traversal over Enron email corpus.

Graph is loaded once at startup and held in module-level memory.
All routes are read-only.
"""
import json
import struct
from pathlib import Path
from functools import lru_cache

import faiss
import networkx as nx
import numpy as np
import ollama
from fastapi import APIRouter, HTTPException, Query

GRAPH_DIR = Path(__file__).parent.parent.parent / "graph"
EMBED_DIMS = 768

router = APIRouter()


# ---------------------------------------------------------------------------
# Graph singleton — loaded once on first request
# ---------------------------------------------------------------------------

_graph: nx.DiGraph | None = None
_index: faiss.IndexFlatIP | None = None
_email_ids: list[str] | None = None


def _load():
    global _graph, _index, _email_ids
    if _graph is not None:
        return
    with open(GRAPH_DIR / "graph.json") as f:
        _graph = nx.node_link_graph(json.load(f), edges="edges")
    # Use v3 index (gemma-extracted + nomic search_document: prefix) when available
    v3_index = GRAPH_DIR / "faiss_v3.index"
    v3_ids = GRAPH_DIR / "email_ids_v3.json"
    if v3_index.exists() and v3_ids.exists():
        _index = faiss.read_index(str(v3_index))
        with open(v3_ids) as f:
            _email_ids = json.load(f)
    else:
        _index = faiss.read_index(str(GRAPH_DIR / "faiss.index"))
        with open(GRAPH_DIR / "email_ids.json") as f:
            _email_ids = json.load(f)


def _embed(text: str) -> np.ndarray:
    # search_query: prefix pairs with search_document: used during indexing
    prefixed = f"search_query: {text}"[:2048]
    resp = ollama.embed(model="nomic-embed-text", input=prefixed)
    vec = np.array(resp["embeddings"][0], dtype=np.float32).reshape(1, -1)
    faiss.normalize_L2(vec)
    return vec


def _email_node(node_id: str) -> dict:
    data = dict(_graph.nodes[node_id])
    data["id"] = node_id
    return data


def _person_node(node_id: str) -> dict:
    data = dict(_graph.nodes[node_id])
    data["id"] = node_id
    return data


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@router.get("/search")
def search_emails(
    q: str = Query(..., min_length=1),
    limit: int = Query(default=5, le=20),
):
    """Semantic search over all email nodes. Returns top-k emails ranked by
    cosine similarity to the query. Each result includes sender, recipients,
    subject, date, body, and score."""
    _load()
    vec = _embed(q)
    scores, indices = _index.search(vec, limit)

    results = []
    for score, idx in zip(scores[0], indices[0]):
        if idx < 0:
            continue
        eid = _email_ids[idx]
        node = _email_node(eid)
        node["score"] = float(score)
        results.append(node)
    return results


@router.get("/person/emails")
def get_person_emails(
    person_id: str = Query(..., description="Email address of the person"),
    role: str = Query(default="sent", description="'sent' or 'received' or 'all'"),
    q: str = None,
    limit: int = Query(default=10, le=50),
):
    """Get emails connected to a person. Optionally rank by semantic similarity
    to q. role='sent' returns emails they authored; 'received' returns emails
    they received; 'all' returns both."""
    _load()
    pid = person_id.lower().strip()
    if pid not in _graph:
        raise HTTPException(status_code=404, detail="Person not found")

    edge_types = {"sent": {"SENT"}, "received": {"RECEIVED"}, "all": {"SENT", "RECEIVED"}}
    allowed = edge_types.get(role, {"SENT"})

    email_ids = [
        nbr for nbr, data in _graph[pid].items()
        if data.get("edge_type") in allowed
        and _graph.nodes[nbr].get("node_type") == "email"
    ]

    if not email_ids:
        return []

    if q:
        qvec = _embed(q)[0]
        scored = []
        for eid in email_ids:
            # Look up the FAISS position for this email
            try:
                pos = _email_ids.index(eid)
                vec = _index.reconstruct(pos)
                sim = float(np.dot(qvec, vec))
                scored.append((eid, sim))
            except Exception:
                scored.append((eid, 0.0))
        scored.sort(key=lambda x: -x[1])
        email_ids = [eid for eid, _ in scored]

    results = []
    for eid in email_ids[:limit]:
        node = _email_node(eid)
        results.append(node)
    return results


@router.get("/person/{person_id:path}")
def get_person(person_id: str):
    """Look up a person node by email address. Returns the node with its id,
    email_addr, and label."""
    _load()
    pid = person_id.lower().strip()
    if pid not in _graph or _graph.nodes[pid].get("node_type") != "person":
        raise HTTPException(status_code=404, detail="Person not found")
    return _person_node(pid)


@router.get("/email/{email_id}")
def get_email(email_id: str):
    """Get a full email node by id — includes subject, body, sender, recipients,
    date, thread_key, and connected person ids."""
    _load()
    if email_id not in _graph or _graph.nodes[email_id].get("node_type") != "email":
        raise HTTPException(status_code=404, detail="Email not found")

    node = _email_node(email_id)

    # Attach connected person info
    senders = [
        n for n, data in _graph.pred[email_id].items()
        if data.get("edge_type") == "SENT"
    ]
    recipients = [
        n for n, data in _graph.pred[email_id].items()
        if data.get("edge_type") == "RECEIVED"
    ]
    node["sender_id"]    = senders[0] if senders else None
    node["recipient_ids"] = recipients

    return node


@router.get("/email/{email_id}/neighbors")
def get_email_neighbors(
    email_id: str,
    limit: int = Query(default=10, le=30),
):
    """Return the graph neighborhood of an email: sender person node, recipient
    person nodes, and thread-sibling email nodes."""
    _load()
    if email_id not in _graph:
        raise HTTPException(status_code=404, detail="Email not found")

    sender = None
    recipients = []
    thread_emails = []

    for nbr, data in _graph.pred[email_id].items():
        et = data.get("edge_type")
        ndata = _graph.nodes[nbr]
        if et == "SENT" and ndata.get("node_type") == "person":
            sender = _person_node(nbr)
        elif et == "RECEIVED" and ndata.get("node_type") == "person":
            recipients.append(_person_node(nbr))

    for nbr, data in _graph.succ[email_id].items():
        if data.get("edge_type") == "IN_THREAD" and _graph.nodes[nbr].get("node_type") == "email":
            thread_emails.append({
                "id": nbr,
                "subject": _graph.nodes[nbr]["subject"],
                "from_addr": _graph.nodes[nbr]["from_addr"],
                "date": _graph.nodes[nbr]["date"],
            })

    return {
        "sender": sender,
        "recipients": recipients[:limit],
        "thread_emails": sorted(thread_emails, key=lambda x: x["date"])[:limit],
    }
