"""
Seed harness — the starting program OpenEvolve evolves.

Contract (fixed): `answer(question: str, tools) -> dict` returning {"text": str, "doc_ids": list[str]}.
`tools` is the benchmark's toolbox (see lab/bench/*/primitives.py DESCRIPTION). The task model
is only reachable through tools.llm. Everything between the EVOLVE-BLOCK markers may change.
"""
import hashlib
import json

# EVOLVE-BLOCK-START
PLANNER = """\
You are a search planner for a document retrieval system.
Given a question, output a JSON object {"queries": [...]} where each entry is:
  "query"  — natural language (3-8 words) capturing one distinct fact or person to find
  "date"   — optional, if the question names a specific date, as "DD Mon YYYY" e.g. "12 Jan 2001"
  "author" — optional, part of the author's address or name if known
One entry per distinct piece of information needed. Output only JSON."""

SYNTHESIZE = """\
You are an analyst. You get a question and a set of documents.
Identify which sentences or phrases directly answer the question and copy them exactly as written.
Do not summarise, rephrase, or add your own words."""

EXTRACT = """\
You receive passages an analyst marked as relevant. Produce the final answer using only that quoted text.
Do not add, rephrase or interpret. If nothing is relevant, output: NOT FOUND"""


def _key(doc):
    return hashlib.md5((doc["author"] + doc["date"][:16] + doc["text"][:200]).encode()).hexdigest()


def _fmt(doc):
    return (f"[{doc['date']}] From: {doc['author']}\nTo: {', '.join(doc['recipients'][:4])}\n"
            f"Subject: {doc['title']}\n{doc['text'][:1200]}")


def plan(question, tools):
    raw = tools.llm(PLANNER, question, json_mode=True)
    try:
        queries = json.loads(raw).get("queries") or []
        return [q for q in queries if isinstance(q, dict) and q.get("query")] or [{"query": question[:200]}]
    except Exception:
        return [{"query": question[:200]}]


def retrieve(targets, tools):
    docs, seen = [], set()

    def add(d):
        k = _key(d)
        if d["id"] not in seen and k not in seen:
            seen.update({d["id"], k})
            docs.append(d)

    for t in targets:
        hits = tools.search(t["query"], k=10)
        for d in hits:
            add(d)
        for d in hits:
            for s in tools.links(d["id"]):
                add(s)
        if t.get("date") and t.get("author"):
            for d in tools.find(author=t["author"], date_contains=t["date"], limit=30):
                add(d)
    return docs


def answer(question, tools):
    targets = plan(question, tools)
    docs = retrieve(targets, tools)
    context = "\n\n---\n\n".join(_fmt(d) for d in docs) or "[no documents]"
    marked = tools.llm(SYNTHESIZE, f"Question: {question}\n\nDocuments:\n\n{context}", max_tokens=1024)
    final = tools.llm(EXTRACT, f"Question: {question}\n\nAnalyst output:\n\n{marked}", max_tokens=512)
    return {"text": final, "doc_ids": [d["id"] for d in docs]}
# EVOLVE-BLOCK-END
