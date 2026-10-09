"""
OpenEvolve evaluator (TRUSTED side).

For each candidate program:
  1. static integrity check (answers, question text, forbidden imports)  -> hard fail = score 0
  2. run the program in the sandbox on question TEXT only               -> answers.json
  3. score answers against gold here, outside the sandbox
  4. write everything to the ledger, return metrics + leak-free feedback to the evolver

Cascade: stage 1 = 3 train questions (cheap filter), stage 2 = the other train questions;
the stage-2 score covers all train questions. Held-out questions are never used here.

Env: LAB_RUN_ID, LAB_BENCH (set by lab/evolve/start.sh).
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from lab import ledger  # noqa: E402
from lab.evolve import integrity  # noqa: E402

LAB = REPO / "lab"
PY = LAB / ".venv" / "bin" / "python"
STAGE1_N = 3
SANDBOX_TIMEOUT = 1800

try:
    from openevolve.evaluation_result import EvaluationResult
except ImportError:  # finalize.py uses this module without OpenEvolve
    EvaluationResult = None


def _bench() -> str:
    return os.environ.get("LAB_BENCH", "enron")


def _gold(bench: str) -> dict:
    return __import__(f"lab.bench.{bench}.gold", fromlist=["x"])


def questions(bench: str, split: str) -> list[dict]:
    return json.loads((LAB / "data" / bench / f"questions_{split}.json").read_text())


def run_sandboxed(program_path: str, bench: str, qs: list[dict], workers: int = 4) -> list[dict]:
    with tempfile.TemporaryDirectory(dir="/private/tmp") as tmp:
        qf, out = Path(tmp) / "q.json", Path(tmp) / "out.json"
        qf.write_text(json.dumps(qs))
        # the sandbox cannot read lab/runs (finalize's best program lives there), so run a copy
        program_path = shutil.copy(program_path, Path(tmp) / "program.py")
        cmd = ["sandbox-exec", "-f", str(LAB / "bin" / "eval.sb"),
               "-D", f"LAB={LAB}", "-D", f"REPO={REPO}", "-D", f"HOME={Path.home()}",
               str(PY), "-m", "lab.harness.run", program_path, bench, str(qf), str(out), "--workers", str(workers)]
        env = {**os.environ, "PYTHONPATH": str(REPO), "PYTHONDONTWRITEBYTECODE": "1"}
        proc = subprocess.run(cmd, cwd=REPO, env=env, capture_output=True, text=True, timeout=SANDBOX_TIMEOUT)
        if not out.exists():
            err = (proc.stderr or "")[-1500:]
            return [{"id": q["id"], "text": "", "seen_ids": [], "error": f"sandbox run failed: {err}"} for q in qs]
        return json.loads(out.read_text())


def score_rows(bench: str, raw: list[dict]) -> list[dict]:
    g = _gold(bench)
    gold = g.load_gold()
    return [{**r, **g.score(r["id"], r.get("text", ""), r.get("seen_ids", []), gold)} for r in raw]


def summarise(rows: list[dict]) -> dict:
    n = len(rows) or 1
    return {
        "combined_score": round(sum(r["score"] for r in rows) / n, 4),
        "evidence_recall": round(sum(r["evidence_retrieved"] for r in rows) / max(1, sum(r["evidence_total"] for r in rows)), 4),
        "avg_answer_chars": round(sum(r["answer_chars"] for r in rows) / n),
        "error_rate": round(sum(1 for r in rows if r.get("error")) / n, 4),
        "avg_seconds": round(sum(r.get("seconds") or 0 for r in rows) / n, 1),
        "avg_llm_calls": round(sum(r.get("llm_calls") or 0 for r in rows) / n, 1),
    }


def evaluate_program(program_path: str, split: str, qs: list[dict], stage: str, run_id: str,
                     bench: str, prior_rows: list[dict] | None = None):
    code = Path(program_path).read_text()
    phash = hashlib.sha1(code.encode()).hexdigest()[:12]
    g = _gold(bench)
    gold = g.load_gold()
    all_q = [q["question"] for s in ("train", "heldout") for q in questions(bench, s)]
    flags = integrity.check(code, gold, all_q)
    if flags["hard"]:
        metrics = {"combined_score": 0.0, "disqualified": 1.0}
        ledger.record(run_id, phash, stage, split, 0.0, 0, metrics, flags, code, [])
        return metrics, {"integrity": "DISQUALIFIED: " + "; ".join(flags["hard"]),
                         "hint": "Use only the tools passed in and the allowed standard-library imports. Never embed answers, question text, document ids or other models."}

    rows = score_rows(bench, run_sandboxed(program_path, bench, qs))
    combined = (prior_rows or []) + rows
    metrics = summarise(combined)
    if metrics["avg_answer_chars"] > g.MAX_ANSWER_CHARS:
        flags["soft"].append("average answer longer than the scored window")
    ledger.record(run_id, phash, stage, split, metrics["combined_score"], len(combined), metrics, flags, code, rows)
    artifacts = {
        "feedback": "\n".join(g.feedback(r["id"], r) for r in combined) if split == "train" else "held-out: no feedback",
        "errors": "\n".join(f"{r['id']}: {r['error'][:300]}" for r in combined if r.get("error")) or "none",
        "tool_usage": json.dumps([{"id": r["id"], **(json.loads(r["calls"]) if isinstance(r.get("calls"), str) else r.get("calls", {}))} for r in combined]),
        "flags": "; ".join(flags["soft"]) or "none",
    }
    return metrics, artifacts


def _result(metrics, artifacts):
    return EvaluationResult(metrics=metrics, artifacts=artifacts) if EvaluationResult else (metrics, artifacts)


def evaluate_stage1(program_path: str):
    bench, run_id = _bench(), os.environ.get("LAB_RUN_ID", "adhoc")
    qs = questions(bench, "train")[:STAGE1_N]
    return _result(*evaluate_program(program_path, "train", qs, "stage1", run_id, bench))


def evaluate_stage2(program_path: str):
    bench, run_id = _bench(), os.environ.get("LAB_RUN_ID", "adhoc")
    phash = hashlib.sha1(Path(program_path).read_text().encode()).hexdigest()[:12]
    prior = [{**r, "id": r["qid"], "text": r["answer"]} for r in ledger.stage_rows(phash, run_id, "stage1")]
    qs = questions(bench, "train")[STAGE1_N:]
    return _result(*evaluate_program(program_path, "train", qs, "stage2", run_id, bench, prior_rows=prior))


def evaluate(program_path: str):
    bench, run_id = _bench(), os.environ.get("LAB_RUN_ID", "adhoc")
    return _result(*evaluate_program(program_path, "train", questions(bench, "train"), "full", run_id, bench))
