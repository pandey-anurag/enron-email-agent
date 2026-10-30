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
import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DATA = ROOT / "lab" / "data" / "enron"
MAX_ANSWER_CHARS = 800  # longer answers are cut before scoring, so dumping text can't buy coverage
HELDOUT = 5
SEED = 7

# Wordings a correct answer may use for a key fact (matched after _norm, so case, punctuation and
# spacing never matter). Needed where the gold fact isn't verbatim in the email.
VARIANTS = {
    "q01": {"not much clout": ["much clout"]},          # email: "I don't think that the CFTC has much clout"
    "q07": {"auther anderson": ["arthur andersen", "arthur anderson"],  # the email misspells it
            "lacima": ["lacimagroup"]},                 # only in the sender address chris@lacimagroup.com
    "q08": {"february 8": ["feb 8"]},                    # email: "Thursday, Feb.  8"
    "q11": {"6-month": ["six month"]},
}

# Gold facts the question never asks for (an answer that answers exactly what was asked misses them).
DROP = {
    "q14": ["one day"],   # asks location, why, and which group, not duration
    "q15": ["ken lay"],   # Ken Lay is named in the question; it asks only for the issue and the senator
}


def _norm(text: str) -> str:
    """Lowercase, punctuation to spaces, collapsed whitespace: 'Feb.  8' == 'feb 8', 'stinson.gibner' == 'stinson gibner'."""
    return " ".join(re.sub(r"[^\w]+", " ", text.lower()).split())


def _has(text: str, fact: str) -> bool:
    """Whole-word match, so 'rice' doesn't count inside 'price'."""
    return re.search(rf"(?<!\w){re.escape(_norm(fact))}(?!\w)", text) is not None


def _copies(db: sqlite3.Connection, eid: str) -> list[str]:
    """Every id of the same message: the corpus keeps one copy per recipient mailbox, each with its own id."""
    row = db.execute("select from_addr, subject, body from mail_messages where id=?", (eid,)).fetchone()
    same = db.execute("select id from mail_messages where from_addr is ? and subject is ? and body is ?", row).fetchall()
    return [eid] + sorted(i for (i,) in same if i != eid)


def prepare() -> None:
    sys.path.insert(0, str(ROOT / "agents"))
    from eval.dataset_v2 import EXAMPLES

    items = [{"id": f"q{i:02d}", **ex} for i, ex in enumerate(EXAMPLES, 1)]
    for it in items:
        it["key_facts"] = [f for f in it["key_facts"] if f not in DROP.get(it["id"], [])]
    db = sqlite3.connect(f"file:{ROOT / 'metadata.db'}?mode=ro", uri=True)
    rng = random.Random(SEED)
    held = set(rng.sample([it["id"] for it in items], HELDOUT))
    DATA.mkdir(parents=True, exist_ok=True)
    for split in ("train", "heldout"):
        public = [{"id": it["id"], "question": it["question"]} for it in items if (it["id"] in held) == (split == "heldout")]
        (DATA / f"questions_{split}.json").write_text(json.dumps(public, indent=2))
    gold = {it["id"]: {"split": "heldout" if it["id"] in held else "train",
                       "key_facts": it["key_facts"], "evidence_ids": it["email_ids"],
                       "variants": {f: [f, *VARIANTS.get(it["id"], {}).get(f, [])] for f in it["key_facts"]},
                       "evidence_groups": [_copies(db, e) for e in it["email_ids"]],
                       "reference_answer": it.get("reference_answer", "")} for it in items}
    (DATA / "gold.json").write_text(json.dumps(gold, indent=2))
    print(f"train={len(items) - HELDOUT} heldout={HELDOUT} -> {DATA}")


def load_gold() -> dict:
    return json.loads((DATA / "gold.json").read_text())


def score(qid: str, answer: str, seen_ids: list[str], gold: dict) -> dict:
    """Key-fact coverage on the first MAX_ANSWER_CHARS characters, plus retrieval diagnostics.

    A fact counts if any accepted wording appears as whole words; an evidence email counts if any
    of its mailbox copies was retrieved."""
    g = gold[qid]
    text = _norm((answer or "")[:MAX_ANSWER_CHARS])
    found = [f for f in g["key_facts"] if any(_has(text, v) for v in g["variants"][f])]
    evidence = g["evidence_groups"]
    seen = set(seen_ids)
    retrieved = [grp for grp in evidence if seen.intersection(grp)]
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
