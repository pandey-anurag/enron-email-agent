"""
Enron gold side (TRUSTED — never imported or readable inside the sandbox).

Builds a fixed train / held-out split from agents/eval/dataset_v2.py and writes:
  lab/data/enron/questions_train.json     id + question text only   (sandbox may read)
  lab/data/enron/questions_heldout.json   id + question text only   (sandbox may read)
  lab/data/enron/gold.json                key facts + evidence ids  (sandbox may NOT read)

Run once:  lab/.venv/bin/python -m lab.bench.enron.gold
"""
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DATA = ROOT / "lab" / "data" / "enron"
MAX_ANSWER_CHARS = 800  # longer answers are cut before scoring, so dumping text can't buy coverage
HELDOUT = 5
SEED = 7


def prepare() -> None:
    sys.path.insert(0, str(ROOT / "agents"))
    from eval.dataset_v2 import EXAMPLES

    items = [{"id": f"q{i:02d}", **ex} for i, ex in enumerate(EXAMPLES, 1)]
    rng = random.Random(SEED)
    held = set(rng.sample([it["id"] for it in items], HELDOUT))
    DATA.mkdir(parents=True, exist_ok=True)
    for split in ("train", "heldout"):
        public = [{"id": it["id"], "question": it["question"]} for it in items if (it["id"] in held) == (split == "heldout")]
        (DATA / f"questions_{split}.json").write_text(json.dumps(public, indent=2))
    gold = {it["id"]: {"split": "heldout" if it["id"] in held else "train",
                       "key_facts": it["key_facts"], "evidence_ids": it["email_ids"],
                       "reference_answer": it.get("reference_answer", "")} for it in items}
    (DATA / "gold.json").write_text(json.dumps(gold, indent=2))
    print(f"train={len(items) - HELDOUT} heldout={HELDOUT} -> {DATA}")


def load_gold() -> dict:
    return json.loads((DATA / "gold.json").read_text())


def score(qid: str, answer: str, seen_ids: list[str], gold: dict) -> dict:
    """Key-fact coverage on the first MAX_ANSWER_CHARS characters, plus retrieval diagnostics."""
    g = gold[qid]
    text = (answer or "")[:MAX_ANSWER_CHARS].lower()
    found = [f for f in g["key_facts"] if f.lower() in text]
    evidence = g["evidence_ids"]
    retrieved = [e for e in evidence if e in set(seen_ids)]
    return {
        "score": len(found) / len(g["key_facts"]),
        "facts_found": len(found),
        "facts_total": len(g["key_facts"]),
        "evidence_retrieved": len(retrieved),
        "evidence_total": len(evidence),
        "answer_chars": len(answer or ""),
    }


def feedback(qid: str, s: dict) -> str:
    """Leak-free diagnosis for the evolver: counts only, never the facts themselves."""
    if s["evidence_retrieved"] < s["evidence_total"]:
        where = f"retrieval: only {s['evidence_retrieved']}/{s['evidence_total']} needed source documents were ever returned by a tool"
    elif s["facts_found"] < s["facts_total"]:
        where = "answering: all needed source documents were retrieved, but the answer missed required facts"
    else:
        where = "correct"
    long = f"; answer was {s['answer_chars']} chars (only the first {MAX_ANSWER_CHARS} are scored)" if s["answer_chars"] > MAX_ANSWER_CHARS else ""
    return f"{qid}: {s['facts_found']}/{s['facts_total']} facts | {where}{long}"


if __name__ == "__main__":
    prepare()
