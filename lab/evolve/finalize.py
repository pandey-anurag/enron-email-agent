"""
After an evolve run: score every contender on train AND held-out, write the report,
draft tomorrow's post, queue it for approval and send the Telegram summary.

    python -m lab.evolve.finalize <run_id> <benchmark> <run_output_dir>

Contenders (all on the same questions):
  naive-gemma   lab/harness/naive.py with gemma4 8B          (the floor)
  seed-gemma    the program this run started from, gemma4    (before)
  best-gemma    the best evolved program, gemma4             (after)
  naive-qwen    lab/harness/naive.py with qwen3.8 27B        (the big-model reference)
"""
import difflib
import json
import os
import subprocess
import sys
from pathlib import Path

import ollama

from lab import ledger
from lab.evolve import evaluator as ev

LAB = Path(__file__).resolve().parents[1]
BIG = "qwen3.8-27b-32k"
HELDOUT_REPEATS = 3  # gemma is not fully deterministic under parallel load; report mean and spread


def score_contender(name: str, program: str, bench: str, run_id: str, model: str | None = None) -> dict:
    if model:
        os.environ["LAB_TASK_MODEL"] = model
    out = {}
    for split, repeats in (("train", 1), ("heldout", HELDOUT_REPEATS)):
        runs = [ev.evaluate_program(program, split, ev.questions(bench, split), f"final:{name}", run_id, bench)[0]
                for _ in range(repeats)]
        scores = [m["combined_score"] for m in runs]
        m = {k: round(sum(r[k] for r in runs) / len(runs), 4) for k in runs[0]}  # mean of every metric
        m["min"], m["max"] = min(scores), max(scores)
        out[split] = m
    os.environ.pop("LAB_TASK_MODEL", None)
    return out


def write_post(bench: str, table: dict, diff_summary: str, iters: int) -> str:
    facts = json.dumps({k: {s: round(v[s]["combined_score"] * 100, 1) for s in v} for k, v in table.items()}, indent=1)
    prompt = f"""Write a LinkedIn post (max 1,200 characters, first person, plain English, short lines,
no emoji, max 3 hashtags) about today's experiment.

Experiment: an 8B open model (gemma4) answers hard multi-hop questions over the {bench} documents,
running fully locally on one laptop. A 27B open model (qwen3.8) rewrote the harness around it
{iters} times overnight using OpenEvolve; only versions that scored better were kept. Held-out
questions were never seen during evolution.

Scores in % of required facts found (use ONLY these numbers, do not invent others):
{facts}

What the evolved harness changed (summary of the code diff):
{diff_summary}

Lead with the most surprising number. End with one question to the reader."""
    resp = ollama.chat(model=BIG, messages=[{"role": "user", "content": prompt}], think=False,
                       options={"temperature": 0.4, "num_predict": 800})
    return resp["message"]["content"].strip()


def summarise_diff(seed_code: str, best_code: str) -> str:
    diff = "\n".join(difflib.unified_diff(seed_code.splitlines(), best_code.splitlines(), lineterm="", n=1))
    if not diff:
        return "no changes kept"
    resp = ollama.chat(model=BIG, think=False, options={"temperature": 0, "num_predict": 400}, messages=[{
        "role": "user", "content": "Summarise in 3-5 plain bullet points what this code diff changes in a "
                                   f"document question-answering pipeline and why it might help:\n\n{diff[:12000]}"}])
    return resp["message"]["content"].strip()


def main() -> None:
    run_id, bench, out_dir = sys.argv[1], sys.argv[2], Path(sys.argv[3])
    cfg = json.loads(ledger.connect().execute("select config from runs where id=?", (run_id,)).fetchone()["config"])
    seed, best = cfg["seed"], out_dir / "best" / "best_program.py"
    if not best.exists():
        best = Path(seed)

    table = {
        "naive-gemma": score_contender("naive-gemma", str(LAB / "harness" / "naive.py"), bench, run_id),
        "seed-gemma": score_contender("seed-gemma", seed, bench, run_id),
        "best-gemma": score_contender("best-gemma", str(best), bench, run_id),
        "naive-qwen": score_contender("naive-qwen", str(LAB / "harness" / "naive.py"), bench, run_id, model=BIG),
    }
    seed_code, best_code = Path(seed).read_text(), best.read_text()
    diff_summary = summarise_diff(seed_code, best_code)
    con = ledger.connect()
    n_cand = con.execute("select count(distinct program_hash) from candidates where run_id=? and stage like 'stage%'", (run_id,)).fetchone()[0]
    n_dq = con.execute("select count(*) from candidates where run_id=? and score=0 and flags like '%hard\": [\"%'", (run_id,)).fetchone()[0]

    rows = "\n".join(f"| {k} | {v['train']['combined_score']*100:.1f}% | {v['heldout']['combined_score']*100:.1f}% | "
                     f"{v['heldout']['evidence_recall']*100:.0f}% | {v['heldout']['avg_answer_chars']} | "
                     f"{v['heldout']['min']*100:.0f}–{v['heldout']['max']*100:.0f}% |" for k, v in table.items())
    gap = (table["best-gemma"]["train"]["combined_score"] - table["best-gemma"]["heldout"]["combined_score"]) * 100
    report = f"""# {run_id}

| Contender | Train | Held-out (mean of 3) | Held-out evidence recall | Avg answer chars | Held-out range |
|---|---|---|---|---|---|
{rows}

- Candidates evaluated: {n_cand} · disqualified by integrity checks: {n_dq}
- Train → held-out gap for the evolved harness: {gap:+.1f} points (large positive = overfitting)

## What changed
{diff_summary}
"""
    (out_dir / "report.md").write_text(report)
    post = write_post(bench, table, diff_summary, int(cfg.get("iterations", 0)))
    (out_dir / "post.md").write_text(post)
    ledger.finish_run(run_id)

    subprocess.run([str(LAB / "bin" / "queue_draft.sh"), str(out_dir / "post.md")], check=False)
    h = {k: v["heldout"]["combined_score"] * 100 for k, v in table.items()}
    msg = (f"{run_id} done.\nHeld-out: naive {h['naive-gemma']:.0f}% → seed {h['seed-gemma']:.0f}% → "
           f"evolved {h['best-gemma']:.0f}% (Gemma 8B) vs Qwen 27B naive {h['naive-qwen']:.0f}%.\n"
           f"{n_cand} candidates, {n_dq} disqualified, train/held-out gap {gap:+.0f} pts.\n"
           f"Post draft queued in the dashboard. Report: {out_dir}/report.md")
    subprocess.run([str(LAB / "bin" / "notify.sh"), msg], check=False)
    print(report)


if __name__ == "__main__":
    main()
