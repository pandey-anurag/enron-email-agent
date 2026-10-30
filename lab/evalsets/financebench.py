"""
FinanceBench (PatronusAI, open 150, CC-BY-NC): questions over real SEC filings (10-K, 10-Q, 8-K,
earnings). We take the filings with the most questions until ~50 questions; the corpus is every
page of those filings (one doc per page), so the other filings are the distractors.
Gold answers are short numbers or explanations, so every question is judge-scored.

    lab/.venv/bin/python -m lab.evalsets.financebench
"""
import collections
import json

import pymupdf
import requests

from lab.evalsets import common

RAW = common.DATA / "raw" / "financebench"
PDF_URL = "https://github.com/patronus-ai/financebench/raw/main/pdfs/{}.pdf"
TARGET = 50


def _pdf(name: str) -> bytes:
    path = RAW / "pdfs" / f"{name}.pdf"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        r = requests.get(PDF_URL.format(name), timeout=120)
        r.raise_for_status()
        path.write_bytes(r.content)
    return path.read_bytes()


def _page_index(pages: list[str], ev: dict) -> int:
    """FinanceBench page numbers are 0-based in some rows and 1-based in others: pick the page that holds the evidence."""
    probe = " ".join(ev["evidence_text"].split())[:80].lower()
    for p in (ev["evidence_page_num"], ev["evidence_page_num"] - 1, ev["evidence_page_num"] + 1):
        if 0 <= p < len(pages) and probe and probe in " ".join(pages[p].split()).lower():
            return p
    return ev["evidence_page_num"]


def build() -> None:
    rows = [json.loads(line) for line in (RAW / "financebench_merged.jsonl").open()]
    per_doc = collections.Counter(r["doc_name"] for r in rows)
    chosen, n = [], 0
    for doc, k in sorted(per_doc.items(), key=lambda x: (-x[1], x[0])):
        if n >= TARGET:
            break
        chosen.append(doc)
        n += k
    docs, unmatched = [], 0
    pages_of = {}
    for name in chosen:
        pdf = pymupdf.open(stream=_pdf(name), filetype="pdf")
        pages_of[name] = [pg.get_text() for pg in pdf]
        company, period = name.split("_")[0], "_".join(name.split("_")[1:])
        for i, text in enumerate(pages_of[name]):
            docs.append({"id": f"{name}#p{i}", "title": f"{name} page {i + 1}", "text": text,
                         "meta": {"type": "filing", "doc": name, "page": i, "company": company, "period": period}})
    items = []
    for r in rows:
        if r["doc_name"] not in chosen:
            continue
        groups = []
        for ev in r["evidence"]:
            p = _page_index(pages_of[ev["doc_name"]], ev)
            unmatched += p == ev["evidence_page_num"] and " ".join(ev["evidence_text"].split())[:80].lower() not in \
                " ".join(pages_of[ev["doc_name"]][p].split()).lower()
            groups.append([f"{ev['doc_name']}#p{p}"])
        items.append({"id": r["financebench_id"], "question": r["question"], "metric": "judge",
                      "reference_answer": r["answer"] + (f"\n(Justification: {r['justification']})" if r.get("justification") else ""),
                      "answerable": True, "evidence_groups": groups,
                      "meta": {"question_type": r["question_type"], "reasoning": r["question_reasoning"]}})
    print(f"filings: {len(chosen)}, evidence pages not text-matched (kept as given): {unmatched}")
    common.write("financebench", docs, items)


if __name__ == "__main__":
    build()
