"""
Run end-to-end evaluation of the email triage agent against the LangSmith dataset.

Usage:
    # Make sure FastAPI + Ollama are running first, then:
    PYTHONPATH=. .venv/bin/python -m eval.run_eval
    PYTHONPATH=. .venv/bin/python -m eval.run_eval --prefix "fts5-search"

The evaluator scores each answer by checking how many key_facts appear in the
agent's response (case-insensitive substring match). Score = facts_found / total_facts.
A score < 1.0 is a failing answer.

Results are pushed to LangSmith automatically — open the experiment URL printed
at the end to see per-question pass/fail.
"""
import argparse
import asyncio
import sys
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).parent.parent / ".env", override=False)

import langsmith  # noqa: E402
from langsmith import aevaluate  # noqa: E402
from langsmith.schemas import Example, Run  # noqa: E402

from email_triage.agent import graph, graph_with_planner  # noqa: E402

DATASET_NAME = "enron-email-eval-v2"


# ---------------------------------------------------------------------------
# Target: run the agent and return its final text answer
# ---------------------------------------------------------------------------

_active_graph = graph  # switched to graph_with_planner by --planner flag


async def run_agent(inputs: dict) -> dict:
    question = inputs["question"]
    result = await _active_graph.ainvoke({"messages": [("human", question)]})
    answer = result["messages"][-1].content
    return {"answer": answer}


# ---------------------------------------------------------------------------
# DeepSeek pricing constants (USD per 1M tokens, June 2026)
# Source: api-docs.deepseek.com/quick_start/pricing
# ---------------------------------------------------------------------------

DEEPSEEK_V4_FLASH_INPUT  = 0.14   # $/M tokens, cache miss
DEEPSEEK_V4_FLASH_OUTPUT = 0.28
DEEPSEEK_R1_INPUT        = 0.55
DEEPSEEK_R1_OUTPUT       = 2.19


def _calc_cost(input_tokens: int, output_tokens: int, rate_in: float, rate_out: float) -> float:
    return (input_tokens / 1_000_000 * rate_in) + (output_tokens / 1_000_000 * rate_out)


# ---------------------------------------------------------------------------
# Per-example evaluator: key-fact coverage (deterministic, no extra LLM calls)
# ---------------------------------------------------------------------------

def key_facts_coverage(run: Run, example: Example) -> dict:
    answer = ((run.outputs or {}).get("answer") or "").lower()
    key_facts = (example.outputs or {}).get("key_facts", [])

    if not key_facts:
        return {"key": "key_facts_coverage", "score": 0.0, "comment": "no key_facts defined"}

    found = [f for f in key_facts if f.lower() in answer]
    missing = [f for f in key_facts if f.lower() not in answer]
    score = len(found) / len(key_facts)

    comment = f"{len(found)}/{len(key_facts)} facts found"
    if missing:
        comment += f" | missing: {missing}"

    return {"key": "key_facts_coverage", "score": score, "comment": comment}


# ---------------------------------------------------------------------------
# LLM-as-judge evaluator: uses gemma to check semantic fact coverage
# ---------------------------------------------------------------------------

import ollama as _ollama

_JUDGE_PROMPT = """\
Fact: "{fact}"

Answer: {answer}

Is the fact present in the answer, even if worded differently or abbreviated \
(e.g. "Feb. 8" counts as "february 8", "Kenneth Parkhill" counts as "kenneth parkhill")?
Reply with exactly one word: FOUND or MISSING"""


def _judge_one(question: str, fact: str, answer: str) -> bool:
    resp = _ollama.chat(
        model="gemma4:latest",
        messages=[{"role": "user", "content": _JUDGE_PROMPT.format(
            fact=fact, answer=answer[:1500]
        )}],
        options={"temperature": 0},
    )
    verdict = resp["message"]["content"].strip().upper()
    return verdict.startswith("FOUND")


def llm_judge_coverage(run: Run, example: Example) -> dict:
    answer = (run.outputs or {}).get("answer") or ""
    key_facts = (example.outputs or {}).get("key_facts", [])
    question = (example.inputs or {}).get("question", "")

    if not key_facts:
        return {"key": "key_facts_coverage", "score": 0.0, "comment": "no key_facts defined"}

    found, missing = [], []
    for fact in key_facts:
        if _judge_one(question, fact, answer):
            found.append(fact)
        else:
            missing.append(fact)

    score = len(found) / len(key_facts)
    comment = f"{len(found)}/{len(key_facts)} facts found"
    if missing:
        comment += f" | missing: {missing}"

    return {"key": "key_facts_coverage", "score": score, "comment": comment}


# ---------------------------------------------------------------------------
# Cost posting: fetches token counts via the API after eval completes and
# posts cost metrics as session-level feedback so they appear in the
# LangSmith experiment comparison table.
# ---------------------------------------------------------------------------

def _post_cost_metrics(client: langsmith.Client, experiment_name: str) -> None:
    session = client.read_project(project_name=experiment_name)
    runs = list(client.list_runs(
        project_name=experiment_name,
        execution_order=1,
        run_type="chain",
    ))
    inp = sum((r.prompt_tokens or 0) for r in runs)
    out = sum((r.completion_tokens or 0) for r in runs)
    total_k = round((inp + out) / 1000, 1)

    v4_cost = _calc_cost(inp, out, DEEPSEEK_V4_FLASH_INPUT, DEEPSEEK_V4_FLASH_OUTPUT)
    r1_cost = _calc_cost(inp, out, DEEPSEEK_R1_INPUT, DEEPSEEK_R1_OUTPUT)

    metrics = [
        ("cost_deepseek_v4_flash_usd", round(v4_cost, 4),
         f"${v4_cost:.4f}  ({inp:,} input + {out:,} output tokens)"),
        ("cost_deepseek_r1_usd", round(r1_cost, 4),
         f"${r1_cost:.4f}  ({inp:,} input + {out:,} output tokens)"),
        ("total_tokens_k", total_k,
         f"{total_k}K total  ({inp:,} input + {out:,} output)"),
    ]
    for key, score, comment in metrics:
        client.create_feedback(
            run_id=None,
            key=key,
            score=score,
            comment=comment,
            project_id=session.id,
        )

    print(f"\n  cost_deepseek_v4_flash_usd : ${v4_cost:.4f}")
    print(f"  cost_deepseek_r1_usd       : ${r1_cost:.4f}")
    print(f"  total_tokens_k             : {total_k}K  ({inp:,} in + {out:,} out)")


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------

async def main(experiment_prefix: str, dataset_name: str = None, use_planner: bool = False, llm_judge: bool = False) -> None:
    global _active_graph
    if use_planner:
        _active_graph = graph_with_planner
    dataset = dataset_name or DATASET_NAME
    evaluator = llm_judge_coverage if llm_judge else key_facts_coverage
    judge_label = "gemma llm-judge" if llm_judge else "substring match"
    print(f"Running eval: dataset='{dataset}', prefix='{experiment_prefix}', scorer='{judge_label}'")
    print("Ensure FastAPI (port 8000) and Ollama are running.\n")

    results = await aevaluate(
        run_agent,
        data=dataset,
        evaluators=[evaluator],
        experiment_prefix=experiment_prefix,
        max_concurrency=1,  # one at a time — Ollama is single-threaded
        metadata={"retrieval": experiment_prefix},
    )

    client = langsmith.Client()

    # Post cost metrics as session-level feedback (visible in comparison table)
    print("\n─── Cost metrics ───────────────────────────────────────────────")
    try:
        _post_cost_metrics(client, results.experiment_name)
    except Exception as exc:
        print(f"  (could not post cost metrics: {exc})")

    # Per-question pass/fail summary
    print("\n─── Results ───────────────────────────────────────────────────")
    try:
        scores = []
        for run in client.list_runs(project_name=results.experiment_name, execution_order=1):
            question = (run.inputs or {}).get("question", "?")[:70]
            feedback = list(client.list_feedback(run_ids=[run.id], feedback_key="key_facts_coverage"))
            if feedback:
                score = feedback[0].score
                scores.append(score)
                status = "PASS" if score == 1.0 else "FAIL"
                comment = feedback[0].comment or ""
                print(f"  [{status}] {question!r}  ({comment})")
            else:
                print(f"  [???] {question!r}  (no feedback yet)")

        if scores:
            avg = sum(scores) / len(scores)
            passed = sum(1 for s in scores if s == 1.0)
            print(f"\n  Overall: {passed}/{len(scores)} passed  |  avg score: {avg:.2f}")
    except Exception as exc:
        print(f"  (could not fetch summary: {exc})")

    print(f"\nExperiment URL: {results.url}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run email triage eval")
    parser.add_argument(
        "--prefix",
        default="semantic-search",
        help="Experiment prefix shown in LangSmith (e.g. 'semantic-search', 'graph-rag')",
    )
    parser.add_argument(
        "--dataset",
        default=DATASET_NAME,
        help="LangSmith dataset name to evaluate against",
    )
    parser.add_argument(
        "--planner",
        action="store_true",
        help="Use the planner-node graph (Option B) instead of the plain ReAct graph",
    )
    parser.add_argument(
        "--llm-judge",
        action="store_true",
        help="Use gemma as LLM judge instead of exact substring matching",
    )
    args = parser.parse_args()
    asyncio.run(main(args.prefix, dataset_name=args.dataset, use_planner=args.planner, llm_judge=args.llm_judge))
