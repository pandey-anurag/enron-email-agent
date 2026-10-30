"""
Run any contender over any evalset: ask every question, score it, write ledger + LangSmith.

A contender is a function (evalset name, question id, question text) -> {text, doc_ids, ...}; the
runner never tells it which gold applies. Scoring happens here, after the answer is final.
"""
import json
import time
from datetime import datetime
from typing import Callable

from lab import ledger
from lab.evalsets import common, lsmith
from lab.evalsets import score as S

Answer = Callable[[str, str, str], dict]


def run(name: str, contender: str, answer: Answer, config: dict, run_id: str | None = None,
        splits=common.SPLITS, limit: int = 0, langsmith: bool = True) -> dict:
    run_id = run_id or f"{contender}-{name}-{datetime.now():%Y%m%d-%H%M}"
    gold = common.load_gold(name)
    ledger.start_run(run_id, name, contender, config)
    result, all_rows = {}, []
    for split in splits:
        qs = common.load_questions(name, split)
        qs = qs[:limit] if limit else qs
        rows = []
        for q in qs:
            t0 = time.time()
            try:
                r = answer(name, q["id"], q["question"])
            except Exception as e:  # one broken question must not end the run
                r = {"text": "", "doc_ids": [], "error": f"{type(e).__name__}: {e}"[:300]}
            r.setdefault("seconds", round(time.time() - t0, 1))
            s = S.score(gold[q["id"]], q["question"], r.get("text", ""), r.get("doc_ids", []))
            row = {"id": q["id"], **s, **r, "calls": {**r.get("calls", {}), "judge": s["judge_reason"]}}
            rows.append(row)
            print(f"{name} {split} {S.feedback(q['id'], s)} | {r['seconds']}s" +
                  (f" | ERROR {r['error'][:100]}" if r.get("error") else ""), flush=True)
        score = sum(r["score"] for r in rows) / len(rows)
        ev_total = sum(r["evidence_total"] for r in rows)
        ev = sum(r["evidence_retrieved"] for r in rows) / ev_total if ev_total else None
        ledger.record(run_id, contender, f"final:{contender}", split, score, len(rows),
                      {"combined_score": score, "evidence_recall": ev}, {"hard": [], "soft": []},
                      json.dumps(config), rows)
        result[split] = {"score": score, "n": len(rows), "evidence_recall": ev}
        print(f"== {name} {split}: {score:.1%} over {len(rows)} questions" +
              (f", evidence recall {ev:.0%}" if ev is not None else ""), flush=True)
        all_rows += rows
    ledger.finish_run(run_id)
    if langsmith:
        result["langsmith"] = lsmith.log_experiment(name, contender, all_rows, {"run_id": run_id, **config})
        print("langsmith experiment:", result["langsmith"], flush=True)
    return result
