"""
Email Triage Agent — plan -> retrieve -> synthesize -> extract.

Pipeline:
  1. plan_node      — LLM decomposes question into search queries
  2. retrieve_node  — FAISS vector match, then graph expansion (thread siblings)
  3. synthesize_node — first LLM marks relevant passages from raw email context
  4. extract_node   — second LLM copies exact text verbatim
"""
import asyncio
import hashlib
import json
import os

import httpx
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langgraph.graph import END, START, StateGraph, MessagesState

from shared.llm import get_llm

_llm = get_llm()

API_BASE = os.getenv("SEEKCURVE_API", "http://localhost:8000")


async def _api(path: str, params: dict = None) -> list | dict:
    async with httpx.AsyncClient(timeout=20.0) as client:
        r = await client.get(
            f"{API_BASE}{path}",
            params={k: v for k, v in (params or {}).items() if v is not None},
        )
        r.raise_for_status()
        return r.json()


# ---------------------------------------------------------------------------
# Prompts
# ---------------------------------------------------------------------------

_PLANNER_PROMPT = """\
You are a search planner for an email retrieval system.

Given a user question, output a JSON array of search queries. Each entry:
  "query"  — natural language (3-8 words) capturing one distinct fact or person to find
  "date"   — (optional) if the question mentions a specific date, include it as "DD Mon YYYY" e.g. "12 Jan 2001"
  "sender" — (optional) partial email address of the sender if known, e.g. "kaminski"

One entry per distinct piece of information needed. Output ONLY valid JSON, no fences.

Examples:
Input:  "What did the Sullivan & Cromwell lawyer say about CFTC clout, and what did Chris Long say would defeat the bill?"
Output: [{"query": "Sullivan Cromwell CFTC Capitol Hill clout"}, {"query": "Chris Long CFTC bill defeat single stock future"}]

Input:  "On January 12, 2001, Kaminski forwarded two emails. One was the TRS overview. What was the second?"
Output: [{"query": "TRS overview forwarded AOL"}, {"query": "Kaminski forward January 12 second email", "date": "12 Jan 2001", "sender": "kaminski"}]"""


_SYNTHESIS_PROMPT = """\
You are an email analyst. You will be given a question and a set of raw email excerpts.

Your job: identify which sentences or phrases in the emails directly answer the question.
For each relevant piece, copy it out exactly as written — character for character.
Do not summarize, rephrase, or add your own words. Only output text that exists in the emails."""

_EXTRACTION_PROMPT = """\
You are a consolidation agent. You receive the output of an analyst who has identified relevant passages from emails.

Your job: produce the final answer using only the exact quoted text from the analyst output.
Do not add, rephrase, or interpret. If the analyst found nothing relevant, output: NOT FOUND"""


# ---------------------------------------------------------------------------
# Retrieval — FAISS vector match + graph expansion
# ---------------------------------------------------------------------------

def _body_key(email: dict) -> str:
    """Fingerprint an email by sender + date + first 200 chars of body.

    The Enron corpus stores one copy per recipient mailbox, so the same
    message gets multiple UUIDs with identical content. This key collapses
    those copies so they only consume one FAISS result slot.
    """
    raw = (
        (email.get("from_addr") or "")
        + (email.get("date") or "")[:16]
        + (email.get("body") or "")[:200]
    )
    return hashlib.md5(raw.encode()).hexdigest()


async def _retrieve_one(query: str) -> list[dict]:
    """
    1. FAISS vector search → top matched emails
    2. Deduplicate Enron mailbox copies by content fingerprint
    3. For each unique match, fetch thread siblings from graph
    4. Return deduplicated list of email dicts (with body)
    """
    try:
        matches = await _api("/graph/search", {"q": query, "limit": 10})
    except Exception:
        return []

    if not matches:
        return []

    seen_ids: set[str] = set()
    seen_bodies: set[str] = set()
    emails: list[dict] = []

    def _add(m: dict):
        mid = m.get("id")
        if not mid or mid in seen_ids:
            return
        bkey = _body_key(m)
        if bkey in seen_bodies:
            return  # same message, different mailbox copy — skip
        seen_ids.add(mid)
        seen_bodies.add(bkey)
        emails.append(m)

    # Seed with FAISS matches (already have full bodies)
    for m in matches:
        _add(m)

    # Graph expand: pull thread siblings for each matched email
    async def _expand(email_id: str):
        try:
            neighbors = await _api(f"/graph/email/{email_id}/neighbors", {"limit": 10})
            for sibling in (neighbors.get("thread_emails") or []):
                sid = sibling.get("id")
                if sid and sid not in seen_ids:
                    full = await _api(f"/mail/messages/{sid}")
                    if full:
                        _add(full)
        except Exception:
            pass

    await asyncio.gather(*[_expand(m["id"]) for m in matches if m.get("id")])

    return emails


def _format_email(m: dict) -> str:
    body = (m.get("body") or "")[:1200].strip()
    to_addrs = m.get("to_addrs") or []
    if isinstance(to_addrs, str):
        import json as _json
        try:
            to_addrs = _json.loads(to_addrs)
        except Exception:
            to_addrs = [to_addrs]
    to_line = ", ".join(to_addrs[:4]) if to_addrs else ""
    return (
        f"[{m.get('date', '')}] From: {m.get('from_addr', '')}\n"
        f"To: {to_line}\n"
        f"Subject: {m.get('subject', '')}\n"
        f"{body}"
    )


# ---------------------------------------------------------------------------
# Graph nodes
# ---------------------------------------------------------------------------

class _State(MessagesState):
    targets: list[dict]
    context: str


async def plan_node(state: _State) -> dict:
    question = next(
        (m.content for m in reversed(state["messages"]) if isinstance(m, HumanMessage)),
        state["messages"][-1].content,
    )
    resp = await _llm.ainvoke([
        SystemMessage(content=_PLANNER_PROMPT),
        HumanMessage(content=question),
    ])
    text = resp.content.strip()
    if "```" in text:
        for part in text.split("```"):
            candidate = part.lstrip("json").strip()
            if candidate.startswith("["):
                text = candidate
                break
    try:
        targets = json.loads(text)
        if not isinstance(targets, list) or not targets:
            raise ValueError
    except Exception:
        targets = [{"query": question[:200]}]
    return {"targets": targets}


async def _retrieve_by_date(date: str, sender: str) -> list[dict]:
    """Metadata-only fallback: SQL filter by sender + date substring.
    Used when the question specifies a date that FAISS cannot match semantically."""
    try:
        results = await _api(
            "/mail/messages/by-sender-date",
            {"from_addr": sender, "date_contains": date, "limit": 30},
        )
    except Exception:
        return []
    return results if isinstance(results, list) else []


async def retrieve_node(state: _State) -> dict:
    targets = state.get("targets") or [{"query": state["messages"][-1].content}]

    # For each target: FAISS search always; SQL date-filter when date+sender are present
    async def _fetch_target(t: dict) -> list[dict]:
        results = await _retrieve_one(t["query"])
        if t.get("date") and t.get("sender"):
            date_results = await _retrieve_by_date(t["date"], t["sender"])
            results = results + date_results
        return results

    all_results = await asyncio.gather(*[_fetch_target(t) for t in targets])

    # Merge across queries, deduplicated globally by ID and by body content
    seen_ids: set[str] = set()
    seen_bodies: set[str] = set()
    all_emails: list[dict] = []
    for emails in all_results:
        for e in emails:
            mid = e.get("id")
            if not mid or mid in seen_ids:
                continue
            bkey = _body_key(e)
            if bkey in seen_bodies:
                continue
            seen_ids.add(mid)
            seen_bodies.add(bkey)
            all_emails.append(e)

    context = "\n\n---\n\n".join(_format_email(e) for e in all_emails)
    return {"context": context or "[No emails retrieved]"}


async def synthesize_node(state: _State) -> dict:
    question = next(
        (m.content for m in reversed(state["messages"]) if isinstance(m, HumanMessage)),
        state["messages"][-1].content,
    )
    prompt = f"Question: {question}\n\nEmails:\n\n{state['context']}"
    resp = await _llm.ainvoke([
        SystemMessage(content=_SYNTHESIS_PROMPT),
        HumanMessage(content=prompt),
    ])
    return {"context": resp.content}


async def extract_node(state: _State) -> dict:
    question = next(
        (m.content for m in reversed(state["messages"]) if isinstance(m, HumanMessage)),
        state["messages"][-1].content,
    )
    prompt = f"Question: {question}\n\nAnalyst output:\n\n{state['context']}"
    resp = await _llm.ainvoke([
        SystemMessage(content=_EXTRACTION_PROMPT),
        HumanMessage(content=prompt),
    ])
    return {"messages": [AIMessage(content=resp.content)]}


# ---------------------------------------------------------------------------
# Compiled graph
# ---------------------------------------------------------------------------

_builder = StateGraph(_State)
_builder.add_node("plan", plan_node)
_builder.add_node("retrieve", retrieve_node)
_builder.add_node("synthesize", synthesize_node)
_builder.add_node("extract", extract_node)
_builder.add_edge(START, "plan")
_builder.add_edge("plan", "retrieve")
_builder.add_edge("retrieve", "synthesize")
_builder.add_edge("synthesize", "extract")
_builder.add_edge("extract", END)

graph = _builder.compile()
graph_with_planner = graph
