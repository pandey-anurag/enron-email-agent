"""
Run the agent on every eval question and print a side-by-side diagnostic:
  - Question
  - Agent's actual answer
  - Expected key_facts (FOUND / MISSING)
  - Source email bodies (fetched from API) so we can check if the content is there at all

Usage:
    PYTHONPATH=. .venv/bin/python -m eval.diagnose
    PYTHONPATH=. .venv/bin/python -m eval.diagnose --only-failing
"""
import argparse
import asyncio
import textwrap

import httpx

from email_triage.agent import graph
from eval.dataset_v2 import EXAMPLES

API_BASE = "http://localhost:8000"
WIDTH = 100


def _hr(char="─", label=""):
    if label:
        pad = (WIDTH - len(label) - 2) // 2
        print(char * pad + f" {label} " + char * pad)
    else:
        print(char * WIDTH)


def _wrap(text, indent=4):
    return textwrap.fill(str(text or ""), width=WIDTH - indent, initial_indent=" " * indent,
                         subsequent_indent=" " * indent)


async def _fetch_email(client: httpx.AsyncClient, email_id: str) -> dict:
    try:
        r = await client.get(f"{API_BASE}/mail/messages/{email_id}", timeout=10)
        r.raise_for_status()
        return r.json()
    except Exception as e:
        return {"error": str(e)}


async def run_one(ex: dict) -> dict:
    question = ex["question"]
    result = await graph.ainvoke({"messages": [("human", question)]})
    answer = result["messages"][-1].content

    key_facts = ex["key_facts"]
    answer_lower = answer.lower()
    found = [f for f in key_facts if f.lower() in answer_lower]
    missing = [f for f in key_facts if f.lower() not in answer_lower]

    async with httpx.AsyncClient() as client:
        emails = await asyncio.gather(*[_fetch_email(client, eid) for eid in ex["email_ids"]])

    return {
        "question": question,
        "answer": answer,
        "found": found,
        "missing": missing,
        "passed": not missing,
        "emails": list(emails),
        "reference_answer": ex.get("reference_answer", ""),
    }


def print_result(r: dict, idx: int) -> None:
    passed = r["passed"]
    _hr("═", f"Q{idx+1}  {'PASS' if passed else 'FAIL'}")

    print("\nQUESTION:")
    print(_wrap(r["question"]))

    print("\nAGENT ANSWER:")
    for line in (r["answer"] or "").splitlines():
        print("    " + line)

    print("\nKEY FACTS:")
    for f in r["found"]:
        print(f"    ✓  {f!r}")
    for f in r["missing"]:
        print(f"    ✗  {f!r}  ← MISSING")

    print("\nREFERENCE ANSWER:")
    print(_wrap(r["reference_answer"]))

    print("\nSOURCE EMAILS:")
    for i, em in enumerate(r["emails"]):
        if "error" in em:
            print(f"  [{i+1}] ERROR: {em['error']}")
            continue
        print(f"  [{i+1}] {em.get('date', '')}  From: {em.get('from_addr', '')}")
        print(f"       Subject: {em.get('subject', '')}")
        body = (em.get("body") or "")[:800].strip()
        for line in body.splitlines():
            print("       " + line)
    print()


async def main(only_failing: bool) -> None:
    results = []
    for i, ex in enumerate(EXAMPLES):
        print(f"Running Q{i+1}/{len(EXAMPLES)}...", end="\r", flush=True)
        r = await run_one(ex)
        results.append(r)

    print(" " * 40)

    for i, r in enumerate(results):
        if only_failing and r["passed"]:
            continue
        print_result(r, i)

    passed = sum(1 for r in results if r["passed"])
    avg = sum(len(r["found"]) / (len(r["found"]) + len(r["missing"])) for r in results) / len(results)
    _hr()
    print(f"TOTAL: {passed}/{len(results)} passed  |  avg coverage: {avg:.2f}")
    _hr()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--only-failing", action="store_true",
                        help="Print only questions where at least one fact is missing")
    args = parser.parse_args()
    asyncio.run(main(args.only_failing))
