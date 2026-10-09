"""
Enron primitives: the fixed, pre-built indexes a harness can use, exposed as `tools`.

Built once (by db/ scripts), loaded read-only here. Nothing in this module knows the
questions or the answers — it runs inside the sandbox next to the evolving harness.

Indexes:
  vector   — FAISS over nomic embeddings (graph/faiss_v3.index)
  keyword  — SQLite FTS5 BM25 over subject, body, sender
  threads  — graph_email_thread (reply chains)
  metadata — sender / recipient / date filters on mail_messages
  entities — people and organisations per email (graph_email_person + gemma extraction cache)
  summary  — one-paragraph gemma extraction per email (topic, people, orgs, key facts)
"""
import copy
import os
import json
import re
import sqlite3
from collections import defaultdict
from pathlib import Path

import faiss
import numpy as np
import ollama

ROOT = Path(__file__).resolve().parents[3]
DB = ROOT / "metadata.db"
GRAPH = ROOT / "graph"

TASK_MODEL = os.environ.get("LAB_TASK_MODEL", "gemma4:latest")  # override only in trusted baseline runs
EMBED_MODEL = "nomic-embed-text"
MAX_BODY = 4000


class Tools:
    """The toolbox handed to `answer(question, tools)`. Every call is logged in `self.seen`."""

    def __init__(self):
        self.db = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.index = faiss.read_index(str(GRAPH / "faiss_v3.index"))
        self.ids = json.loads((GRAPH / "email_ids_v3.json").read_text())
        self._summaries = json.loads((GRAPH / "extraction_cache.json").read_text())
        self._entity_index = self._build_entity_index()
        self.seen: set[str] = set()
        self.calls: list[str] = []
        self.llm_calls = 0

    def fork(self) -> "Tools":
        """A per-question view sharing the loaded indexes, with its own call log."""
        t = copy.copy(self)
        t.seen, t.calls, t.llm_calls = set(), [], 0
        return t

    # -- documents -------------------------------------------------------------

    def _doc(self, row) -> dict:
        to = row["to_addrs"]
        try:
            to = json.loads(to) if to else []
        except Exception:
            to = [to]
        self.seen.add(row["id"])
        return {
            "id": row["id"],
            "title": row["subject"] or "",
            "author": row["from_addr"] or "",
            "recipients": to,
            "date": row["date"] or "",
            "text": (row["body"] or "")[:MAX_BODY],
        }

    def get(self, doc_id: str) -> dict | None:
        """Full document by id: {id, title, author, recipients, date, text}."""
        self.calls.append("get")
        row = self.db.execute("select * from mail_messages where id = ?", (doc_id,)).fetchone()
        return self._doc(row) if row else None

    def _get_many(self, ids: list[str]) -> list[dict]:
        out = []
        for i in ids:
            row = self.db.execute("select * from mail_messages where id = ?", (i,)).fetchone()
            if row:
                out.append(self._doc(row))
        return out

    # -- retrieval -------------------------------------------------------------

    def search(self, query: str, k: int = 10) -> list[dict]:
        """Semantic (vector) search. Returns up to k documents, best first."""
        self.calls.append("search")
        resp = ollama.embed(model=EMBED_MODEL, input=f"search_query: {query}"[:2048])
        vec = np.array(resp["embeddings"][0], dtype=np.float32).reshape(1, -1)
        faiss.normalize_L2(vec)
        _, idx = self.index.search(vec, min(k, 50))
        return self._get_many([self.ids[i] for i in idx[0] if i >= 0])

    def keyword(self, query: str, k: int = 10) -> list[dict]:
        """Exact-word BM25 search over title, text and author. Good for names, codes, rare terms."""
        self.calls.append("keyword")
        terms = [t for t in re.findall(r"[A-Za-z0-9]+", query) if len(t) > 2]
        if not terms:
            return []
        expr = " OR ".join(f'"{t}"' for t in terms[:12])
        rows = self.db.execute(
            "select m.id from mail_messages_fts f join mail_messages m on m.rowid = f.rowid "
            "where mail_messages_fts match ? order by bm25(mail_messages_fts) limit ?",
            (expr, min(k, 50)),
        ).fetchall()
        return self._get_many([r["id"] for r in rows])

    def links(self, doc_id: str, limit: int = 10) -> list[dict]:
        """Documents structurally linked to doc_id (same email thread)."""
        self.calls.append("links")
        row = self.db.execute("select thread_key from graph_email_thread where email_id = ?", (doc_id,)).fetchone()
        if not row:
            return []
        rows = self.db.execute(
            "select email_id from graph_email_thread where thread_key = ? and email_id != ? limit ?",
            (row["thread_key"], doc_id, limit),
        ).fetchall()
        return self._get_many([r["email_id"] for r in rows])

    def find(self, author: str = None, recipient: str = None, date_contains: str = None,
             title_contains: str = None, limit: int = 20) -> list[dict]:
        """Metadata filter. Partial, case-insensitive matches. date_contains like '12 Jan 2001'."""
        self.calls.append("find")
        where, args = [], []
        if author:
            where.append("lower(from_addr) like ?"); args.append(f"%{author.lower()}%")
        if recipient:
            where.append("(lower(to_addrs) like ? or lower(cc_addrs) like ?)"); args += [f"%{recipient.lower()}%"] * 2
        if date_contains:
            where.append("date like ?"); args.append(f"%{date_contains}%")
        if title_contains:
            where.append("lower(subject) like ?"); args.append(f"%{title_contains.lower()}%")
        if not where:
            return []
        rows = self.db.execute(
            f"select id from mail_messages where {' and '.join(where)} order by date limit ?", (*args, min(limit, 50))
        ).fetchall()
        return self._get_many([r["id"] for r in rows])

    # -- knowledge graph -------------------------------------------------------

    def _build_entity_index(self) -> dict[str, set[str]]:
        idx: dict[str, set[str]] = defaultdict(set)
        for doc_id, s in self._summaries.items():
            for line in s.splitlines():
                if line.startswith(("People:", "Organizations:", "Projects:")):
                    for name in line.split(":", 1)[1].split(","):
                        name = name.strip().lower()
                        if name and name != "none":
                            idx[name].add(doc_id)
        for r in self.db.execute("select e.email_id, p.email_addr from graph_email_person e join graph_persons p on p.id = e.person_id"):
            local = r["email_addr"].split("@")[0].lower()
            for part in re.split(r"[._-]", local):
                if len(part) > 2:
                    idx[part].add(r["email_id"])
        return idx

    def entities(self, doc_id: str) -> dict:
        """People, organisations and projects mentioned in or attached to a document."""
        self.calls.append("entities")
        out = {"people": [], "orgs": [], "projects": []}
        for line in self._summaries.get(doc_id, "").splitlines():
            key = {"People:": "people", "Organizations:": "orgs", "Projects:": "projects"}.get(line.split(":")[0] + ":")
            if key:
                out[key] = [n.strip() for n in line.split(":", 1)[1].split(",") if n.strip() and n.strip().upper() != "NONE"]
        return out

    def entity_docs(self, name: str, k: int = 20) -> list[dict]:
        """Documents that mention a person, organisation or project (matched on any word of the name)."""
        self.calls.append("entity_docs")
        name = name.lower().strip()
        hits = set(self._entity_index.get(name, set()))
        if not hits:
            for part in name.split():
                if len(part) > 2:
                    hits |= self._entity_index.get(part, set())
        return self._get_many(sorted(hits)[: min(k, 50)])

    def summary(self, doc_id: str) -> str:
        """Short pre-extracted summary of a document (topic, people, organisations, key facts)."""
        self.calls.append("summary")
        return self._summaries.get(doc_id, "")

    # -- the task model --------------------------------------------------------

    def llm(self, system: str, user: str, max_tokens: int = 1024, json_mode: bool = False) -> str:
        """Call the task model (gemma4 8B, fixed). Returns the reply text."""
        self.calls.append("llm")
        self.llm_calls += 1
        resp = ollama.chat(
            model=TASK_MODEL,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            options={"temperature": 0, "num_predict": max_tokens, "num_ctx": 16384},
            format="json" if json_mode else None,
            think=False,  # thinking eats num_predict and returns empty answers; same setting for every task model
        )
        return resp["message"]["content"]


DESCRIPTION = """\
tools.search(query, k=10)            -> list[doc]  semantic vector search
tools.keyword(query, k=10)           -> list[doc]  BM25 exact-word search (names, codes, rare terms)
tools.links(doc_id, limit=10)        -> list[doc]  documents in the same thread
tools.find(author=, recipient=, date_contains=, title_contains=, limit=20) -> list[doc]  metadata filter
tools.entities(doc_id)               -> {people, orgs, projects}
tools.entity_docs(name, k=20)        -> list[doc]  documents mentioning a person/org/project
tools.summary(doc_id)                -> str        pre-extracted summary of a document
tools.get(doc_id)                    -> doc
tools.llm(system, user, max_tokens=1024, json_mode=False) -> str   the task model (gemma4 8B)
doc = {id, title, author, recipients, date, text}   (Enron: title=subject, author=sender, date like 'Fri, 12 Jan 2001 06:55:00 -0800')
"""
