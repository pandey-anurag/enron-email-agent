"""
Experiment runner for the Seekcurve lab.

Runs one configuration (model x mode) over the Enron multi-hop eval and scores it
locally: key-fact coverage by case-insensitive substring match, no LLM judge, no
LangSmith. Deterministic scoring is what lets the nightly loop compare runs.

Modes:
  naive   — one FAISS search with the raw question, top-10 emails, one LLM call
  harness — the full agent in agents/email_triage/agent.py

Usage (FastAPI on :8000 and Ollama must be running):
    lab/.venv/bin/python lab/runner.py --model gemma4:latest --mode harness --label small-harness
    lab/.venv/bin/python lab/runner.py --model qwen3:32b --mode naive --label big-naive --limit 3

The operator agent must NOT edit this file or agents/eval/ — they are the referee.
"""
import argparse
import asyncio
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESULTS = Path(os.getenv("LAB_RESULTS", ROOT / "lab" / "results"))
sys.path.insert(0, str(ROOT / "agents"))

_NAIVE_PROMPT = """\
Answer the question using only the emails below. Be specific: include names,
organisations, dates and exact phrases from the emails. If the emails do not
contain the answer, say NOT FOUND."""


def _strip_thinking(text: str) -> str:
    return re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()


def score(answer: str, key_facts: list[str]) -> tuple[float, list[str]]:
    a = answer.lower()
    missing = [f for f in key_facts if f.lower() not in a]
    return (len(key_facts) - len(missing)) / len(key_facts), missing


async def run_naive(model: str, question: str) -> str:
    from langchain_core.messages import HumanMessage, SystemMessage
    from langchain_ollama import ChatOllama
    from email_triage.agent import _api, _format_email

    try:
        matches = await _api("/graph/search", {"q": question, "limit": 10})
    except Exception:
        matches = []
    context = "\n\n---\n\n".join(_format_email(m) for m in matches) or "[No emails retrieved]"
    llm = ChatOllama(model=model, temperature=0, base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"))
    resp = await llm.ainvoke([
        SystemMessage(content=_NAIVE_PROMPT),
        HumanMessage(content=f"Question: {question}\n\nEmails:\n\n{context}"),
    ])
    return resp.content


async def run_harness(question: str) -> str:
    from email_triage.agent import graph

    result = await graph.ainvoke({"messages": [("human", question)]})
    return result["messages"][-1].content


def _git_rev() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, text=True).strip()
    except Exception:
        return "unknown"


async def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--model", required=True)
    p.add_argument("--mode", choices=["naive", "harness"], required=True)
    p.add_argument("--label", required=True)
    p.add_argument("--limit", type=int, default=0, help="first N questions only (smoke test)")
    p.add_argument("--experiment", default="001-small-vs-big")
    args = p.parse_args()

    # The agent reads AGENT_MODEL at import time, so set it before importing.
    os.environ["AGENT_MODEL"] = args.model
    from eval.dataset_v2 import EXAMPLES

    examples = EXAMPLES[: args.limit] if args.limit else EXAMPLES
    rows = []
    t_all = time.perf_counter()
    for i, ex in enumerate(examples, 1):
        t0 = time.perf_counter()
        try:
            if args.mode == "naive":
                raw = await run_naive(args.model, ex["question"])
            else:
                raw = await run_harness(ex["question"])
            error = None
        except Exception as e:  # a crash scores zero, it does not stop the run
            raw, error = "", f"{type(e).__name__}: {e}"
        answer = _strip_thinking(raw)
        s, missing = score(answer, ex["key_facts"])
        secs = round(time.perf_counter() - t0, 1)
        rows.append({"i": i, "score": s, "missing": missing, "seconds": secs,
                     "answer": answer[:2000], "error": error})
        print(f"[{args.label}] {i}/{len(examples)} score={s:.2f} {secs}s", flush=True)

    mean = sum(r["score"] for r in rows) / len(rows)
    summary = {
        "experiment": args.experiment,
        "label": args.label,
        "model": args.model,
        "mode": args.mode,
        "n": len(rows),
        "score": round(mean, 4),
        "perfect": sum(1 for r in rows if r["score"] == 1.0),
        "minutes": round((time.perf_counter() - t_all) / 60, 1),
        "git": _git_rev(),
        "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    RESULTS.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    (RESULTS / f"{args.label}-{stamp}.json").write_text(json.dumps({**summary, "rows": rows}, indent=2))
    with open(RESULTS / "index.jsonl", "a") as f:
        f.write(json.dumps(summary) + "\n")
    print(json.dumps(summary))


if __name__ == "__main__":
    asyncio.run(main())
