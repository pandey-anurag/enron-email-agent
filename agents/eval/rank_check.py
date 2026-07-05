"""
Diagnostic: for each failing eval question, show where the target emails rank
in FAISS search results across a range of queries and limits.

Usage:
    PYTHONPATH=. python3.11 -m eval.rank_check
"""
import asyncio
import json

import httpx
from langchain_core.messages import HumanMessage, SystemMessage

from email_triage.agent import _PLANNER_PROMPT, _llm
from shared.llm import get_llm

API_BASE = "http://localhost:8000"
SEARCH_LIMIT = 20  # max allowed by /graph/search (le=20)

# Questions where retrieval is failing — target email IDs we need to find
FAILING = [
    {
        "label": "Q9 — Tiger Team (kenneth parkhill, wharton, rice)",
        "question": (
            "Li Sun sent Vince Kaminski an email about TRS deals, which Kaminski forwarded to his "
            "personal AOL address. In a separate email about university projects, Kaminski also "
            "mentioned Li Sun by name. Who was the other person Kaminski listed alongside Li Sun "
            "in that second email, and what two universities were the projects for?"
        ),
        "target_ids": {
            "7a18cb9a-1a46-4119-95cb-19330aed0cf5": "TRS forwarded by Kaminski",
            "1cd30d3e-b80b-4a08-8cf9-a1e7adedef8a": "Tiger Team / Help email (HAS THE ANSWER)",
        },
    },
    {
        "label": "Q15 — Jan 12 forward (update on energy book, stinson gibner)",
        "question": (
            "On January 12, 2001, Kaminski forwarded two separate emails on the same day. "
            "One was Li Sun's TRS overview, forwarded to his personal AOL account. "
            "What was the subject of the second email he forwarded that day, and which Enron "
            "colleague did he send it to?"
        ),
        "target_ids": {
            "7a18cb9a-1a46-4119-95cb-19330aed0cf5": "TRS to AOL",
            "05d63324-89bc-44d7-8ac2-a9578599ba67": "Energy book to Stinson (HAS THE ANSWER)",
        },
    },
    {
        "label": "Q7 — EPRM (auther anderson, lacima)",
        "question": (
            "Two separate EPRM-related emails arrived in Kaminski's inbox from different sources. "
            "Li Sun forwarded a conference presentation given by a specific accounting firm. "
            "Chris Strickland asked Kaminski to review a new EPRM article draft. "
            "What accounting firm gave the presentation Li Sun forwarded, and what company did "
            "Chris Strickland work for?"
        ),
        "target_ids": {
            "f76709ee-7d03-4480-908d-30512dde71b3": "Li Sun EPRM presentation (auther anderson)",
            "88355ee5-8067-49a9-8da7-ac82be465eee": "Strickland EPRM article (lacima)",
        },
    },
    {
        "label": "Q2 — CFTC lawyer (not much clout)",
        "question": (
            "In the CFTC Reauthorization email thread, an external lawyer from Sullivan & Cromwell "
            "and Chris Long each sent separate replies to Mark Haedicke. What did the lawyer say "
            "about the CFTC's political influence on Capitol Hill, and what specific issue "
            "(unrelated to energy) did Chris Long say was most likely to defeat the bill?"
        ),
        "target_ids": {
            "a5f9a5af-8a21-4cd0-852f-74b1d2760e3a": "Raislerk lawyer reply (HAS not much clout)",
            "40f80dab-3559-40dd-a53e-a9f8874304fe": "Chris Long reply",
        },
    },
]


async def get_planner_queries(question: str) -> list[str]:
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
        return [t["query"] for t in targets if "query" in t]
    except Exception:
        return [question[:200]]


async def faiss_search(query: str, limit: int) -> list[dict]:
    async with httpx.AsyncClient(timeout=30.0) as client:
        r = await client.get(f"{API_BASE}/graph/search", params={"q": query, "limit": limit})
        r.raise_for_status()
        return r.json()


async def fetch_email(email_id: str) -> dict:
    async with httpx.AsyncClient(timeout=10.0) as client:
        r = await client.get(f"{API_BASE}/mail/messages/{email_id}")
        r.raise_for_status()
        return r.json()


def hr(label="", char="─", width=100):
    if label:
        pad = (width - len(label) - 2) // 2
        print(char * pad + f" {label} " + char * pad)
    else:
        print(char * width)


async def run_check(case: dict) -> None:
    hr(case["label"], "═")
    print()

    # Step 1: show what the planner generates
    print("PLANNER QUERIES:")
    queries = await get_planner_queries(case["question"])
    for i, q in enumerate(queries):
        print(f"  [{i+1}] {q!r}")
    print()

    # Step 2: fetch target email metadata so we know what we're looking for
    print("TARGET EMAILS (what we need to retrieve):")
    for eid, label in case["target_ids"].items():
        em = await fetch_email(eid)
        print(f"  {label}")
        print(f"    id      : {eid}")
        print(f"    date    : {em.get('date', '?')}")
        print(f"    from    : {em.get('from_addr', '?')}")
        print(f"    subject : {em.get('subject', '?')}")
        body_preview = (em.get("body") or "")[:200].replace("\n", " ").strip()
        print(f"    body[0:200]: {body_preview!r}")
    print()

    # Step 3: for each planner query, search with high limit and show rank of target emails
    print(f"FAISS RANK CHECK (limit={SEARCH_LIMIT}):")
    for query in queries:
        print(f"\n  Query: {query!r}")
        results = await faiss_search(query, SEARCH_LIMIT)
        result_ids = [r.get("id") for r in results]

        for eid, label in case["target_ids"].items():
            if eid in result_ids:
                rank = result_ids.index(eid) + 1
                score = next((r.get("score", "?") for r in results if r.get("id") == eid), "?")
                print(f"    RANK #{rank:>3}  score={score:.4f}  ← {label}")
            else:
                print(f"    NOT IN TOP {SEARCH_LIMIT}              ← {label}")

        # Also show what IS in top-5 so we can see what's beating the target
        print(f"\n  Top 5 results for this query:")
        for i, r in enumerate(results[:5]):
            rid = r.get("id", "?")
            marker = ""
            if rid in case["target_ids"]:
                marker = "  *** TARGET ***"
            score = r.get("score", 0)
            subject = r.get("subject", "?")
            from_addr = r.get("from_addr", "?")
            print(f"    #{i+1}  score={score:.4f}  from={from_addr!r}  subj={subject!r}{marker}")

    print()


async def main():
    for case in FAILING:
        await run_check(case)
        print()

    hr("DONE")


if __name__ == "__main__":
    asyncio.run(main())
