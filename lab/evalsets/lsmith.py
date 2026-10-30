"""
LangSmith side of the evalsets (TRUSTED — runs outside the sandbox; the key lives in lab/.env).

One LangSmith dataset per evalset (lab-<name>), gold in the example outputs; every harness version
is one experiment on each dataset, so versions compare side by side in the UI. Answers are produced
and scored locally (score.py, same numbers as the ledger); this module only uploads them.
"""
from dotenv import dotenv_values
from langsmith import Client, evaluate

from lab.evalsets import common


def client() -> Client:
    return Client(api_key=dotenv_values(common.LAB / ".env")["LANGSMITH_API_KEY"])


def dataset_name(name: str) -> str:
    return f"lab-{name}"


def ensure_dataset(c: Client, name: str) -> None:
    if c.has_dataset(dataset_name=dataset_name(name)):
        return
    gold = common.load_gold(name)
    qs = [q for s in common.SPLITS for q in common.load_questions(name, s)]
    ds = c.create_dataset(dataset_name(name), description=f"lab evalset '{name}' ({len(qs)} questions); "
                          "scored by lab/evalsets/score.py on the first 800 chars of the answer.")
    c.create_examples(
        dataset_id=ds.id,
        inputs=[{"qid": q["id"], "question": q["question"]} for q in qs],
        outputs=[{"reference_answer": gold[q["id"]]["reference_answer"], "key_facts": gold[q["id"]]["key_facts"],
                  "metric": gold[q["id"]]["metric"], "answerable": gold[q["id"]]["answerable"],
                  "evidence_sources": len(gold[q["id"]]["evidence_groups"])} for q in qs],
        splits=[gold[q["id"]]["split"] for q in qs],
        metadata=[{"qid": q["id"], **gold[q["id"]].get("meta", {})} for q in qs],
    )


def log_experiment(name: str, experiment: str, rows: list[dict], metadata: dict) -> str:
    """Upload already-scored rows ({id, text, score, metric, ..., evidence_*}) as one experiment on lab-<name>."""
    c = client()
    ensure_dataset(c, name)
    by_id = {r["id"]: r for r in rows}
    examples = [e for e in c.list_examples(dataset_name=dataset_name(name)) if e.inputs["qid"] in by_id]

    def target(inputs: dict) -> dict:
        r = by_id[inputs["qid"]]
        return {"answer": r.get("text") or "", "score": r["score"], "metric": r["metric"],
                "facts": f"{r['facts_found']}/{r['facts_total']}" if r["metric"] == "facts" else r.get("judge_reason", ""),
                "evidence": [r["evidence_retrieved"], r["evidence_total"]],
                "seconds": r.get("seconds"), "error": r.get("error")}

    def correctness(run, example) -> dict:
        return {"key": "correctness", "score": run.outputs["score"], "comment": run.outputs["facts"]}

    def evidence_recall(run, example) -> dict:
        got, total = run.outputs["evidence"]
        return {"key": "evidence_recall", "score": got / total if total else None, "comment": f"{got}/{total}"}

    res = evaluate(target, data=examples, evaluators=[correctness, evidence_recall], client=c,
                   experiment_prefix=experiment, metadata={"evalset": name, **metadata}, max_concurrency=4)
    return res.experiment_name
