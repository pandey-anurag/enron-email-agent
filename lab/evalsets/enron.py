"""
Enron: 6,114 emails (Kaminski mailbox) and the 15 multi-email questions, same split and fixed gold
as lab/bench/enron/gold.py, written in the common evalset format.

    lab/.venv/bin/python -m lab.evalsets.enron
"""
import json
import sqlite3

from lab.bench.enron import gold as G
from lab.evalsets import common

DB = common.LAB.parent / "metadata.db"


def build() -> None:
    G.prepare()  # refresh lab/data/enron/gold.json from the source questions (fixes applied there)
    old = G.load_gold()
    qs = {q["id"]: q["question"] for s in common.SPLITS for q in json.loads(
        (common.DATA / "enron" / f"questions_{s}.json").read_text())}
    db = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    docs = []
    for id_, frm, to, cc, date, subj, body in db.execute(
            "select id, from_addr, to_addrs, cc_addrs, date, subject, body from mail_messages"):
        to, cc = json.loads(to or "[]"), json.loads(cc or "[]")
        head = f"From: {frm or ''}\nTo: {', '.join(to)}\nCc: {', '.join(cc)}\nDate: {date or ''}\nSubject: {subj or ''}"
        docs.append({"id": id_, "title": subj or "", "text": f"{head}\n\n{body or ''}",
                     "meta": {"type": "email", "author": frm or "", "recipients": to + cc, "date": date or ""}})
    items = [{"id": qid, "question": qs[qid], "split": g["split"], "metric": "facts",
              "key_facts": g["key_facts"], "variants": {f: v[1:] for f, v in g["variants"].items()},
              "reference_answer": g["reference_answer"], "answerable": True,
              "evidence_groups": g["evidence_groups"], "evidence_ids": g["evidence_ids"]}
             for qid, g in sorted(old.items())]
    common.write("enron", docs, items)


if __name__ == "__main__":
    build()
