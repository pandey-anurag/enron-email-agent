"""
One on-disk format for every evalset, so harnesses, the control and the scorer never know which
dataset they run on.

    lab/data/<name>/docs.jsonl              {id, title, text, meta}       the corpus (harness may read)
    lab/data/<name>/docs_clean.jsonl        same ids, clean text           optional: only where `text` is noisy OCR
    lab/data/<name>/questions_<split>.json  [{id, question}]               harness may read
    lab/data/<name>/gold.json               {qid: gold item}               harness may NOT read (sandbox-denied)

Gold item:
    split            "train" | "heldout"
    metric           "facts"  — share of key_facts found (any listed variant counts), see score.py
                     "judge"  — Gemma compares the answer with reference_answer
    key_facts        [str]                (metric "facts")
    variants         {fact: [wordings]}   (metric "facts"; every fact maps to at least itself)
    reference_answer str                  (always; what "judge" grades against)
    answerable       bool                 false: the right answer is that the documents don't say
    evidence_groups  [[doc id, ...], ...] each group is one needed source; any id in a group counts
"""
import json
import random
from pathlib import Path

LAB = Path(__file__).resolve().parents[1]
DATA = LAB / "data"
SPLITS = ("train", "heldout")


def write(name: str, docs: list[dict], items: list[dict], heldout_share: float = 0.3, seed: int = 7,
          clean: dict[str, str] | None = None) -> None:
    """items: [{id, question, metric, key_facts?, reference_answer, answerable, evidence_groups}]."""
    out = DATA / name
    out.mkdir(parents=True, exist_ok=True)
    unique = {}
    for d in docs:
        unique.setdefault(d["id"], d)  # some sources list the same artifact twice
    docs = list(unique.values())
    ids = set(unique)
    for it in items:
        missing = [g for g in it["evidence_groups"] if not ids.intersection(g)]
        assert not missing, f"{name} {it['id']}: evidence not in corpus: {missing[:2]}"
        it.setdefault("key_facts", [])
        it["variants"] = {f: [f, *it.get("variants", {}).get(f, [])] for f in it["key_facts"]}
    if all("split" in it for it in items):  # a converter may keep an existing split
        held = {it["id"] for it in items if it["split"] == "heldout"}
    else:
        rng = random.Random(seed)
        held = set(rng.sample([it["id"] for it in items], round(len(items) * heldout_share)))
    with (out / "docs.jsonl").open("w") as f:
        for d in docs:
            f.write(json.dumps({"id": d["id"], "title": d.get("title", ""), "text": d["text"], "meta": d.get("meta", {})}) + "\n")
    if clean:
        with (out / "docs_clean.jsonl").open("w") as f:
            for d in docs:
                f.write(json.dumps({"id": d["id"], "text": clean.get(d["id"], d["text"])}) + "\n")
    for split in SPLITS:
        public = [{"id": it["id"], "question": it["question"]} for it in items if (it["id"] in held) == (split == "heldout")]
        (out / f"questions_{split}.json").write_text(json.dumps(public, indent=2))
    gold = {it["id"]: {**{k: v for k, v in it.items() if k not in ("id", "question")},
                       "split": "heldout" if it["id"] in held else "train"}
            for it in items}
    (out / "gold.json").write_text(json.dumps(gold, indent=2))
    print(f"{name}: {len(docs)} docs, {len(items)} questions ({len(items) - len(held)} train / {len(held)} held-out) -> {out}")


def load_docs(name: str, clean: bool = False) -> dict[str, dict]:
    docs = {}
    with (DATA / name / "docs.jsonl").open() as f:
        for line in f:
            d = json.loads(line)
            docs[d["id"]] = d
    path = DATA / name / "docs_clean.jsonl"
    if clean and path.exists():
        with path.open() as f:
            for line in f:
                d = json.loads(line)
                docs[d["id"]] = {**docs[d["id"]], "text": d["text"]}
    return docs


def load_questions(name: str, split: str) -> list[dict]:
    return json.loads((DATA / name / f"questions_{split}.json").read_text())


def load_gold(name: str) -> dict:
    return json.loads((DATA / name / "gold.json").read_text())


def evalsets() -> list[str]:
    return sorted(p.parent.name for p in DATA.glob("*/gold.json"))
