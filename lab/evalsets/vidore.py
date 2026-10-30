"""
ViDoRe V3 (ILLUIN/vidore, 2026, CC-BY-4.0), HR (EU reports) and Industrial (technical manuals):
real enterprise PDFs with tables, charts and infographics. Questions were written without seeing
the pages; relevant pages and answers are human-verified. Page text is the dataset's markdown.
English, question-format queries only, at most MAX_PAGES relevant pages, ~25 per corpus mixed over
query types; judge-scored.

    lab/.venv/bin/python -m lab.evalsets.vidore
"""
import collections
import random

import pyarrow.parquet as pq

from lab.evalsets import common

RAW = common.DATA / "raw"
CORPORA = {"hr": "vidore_v3_hr", "industrial": "vidore_v3_industrial"}
PER_CORPUS = 25
MAX_PAGES = 8
SEED = 7


def _t(c: str, cfg: str, columns=None) -> list[dict]:
    """All parquet shards of one config (the industrial corpus is split over several files)."""
    return [r for f in sorted((RAW / c / cfg / "test").glob("*.parquet")) for r in pq.read_table(f, columns=columns).to_pylist()]


def build() -> None:
    docs, items = [], []
    rng = random.Random(SEED)
    for short, c in CORPORA.items():
        for p in _t(c, "corpus", ["corpus_id", "doc_id", "markdown", "page_number_in_doc"]):
            docs.append({"id": f"{short}:{p['corpus_id']}", "title": f"{p['doc_id']} page {p['page_number_in_doc']}",
                         "text": p["markdown"] or "",
                         "meta": {"type": "pdf_page", "corpus": short, "doc": p["doc_id"], "page": p["page_number_in_doc"]}})
        pages = collections.defaultdict(list)
        for r in _t(c, "qrels"):
            if r["score"] > 0:
                pages[r["query_id"]].append(f"{short}:{r['corpus_id']}")
        by_type = collections.defaultdict(list)
        for q in _t(c, "queries"):
            qid = int(q["query_id"])
            if q["language"] == "english" and q["query_format"] == "question" and 0 < len(pages[qid]) <= MAX_PAGES:
                by_type[q["query_type_for_generation"]].append((q, sorted(set(pages[qid]))))
        picked = []
        while len(picked) < PER_CORPUS and any(by_type.values()):  # round-robin over query types
            for t in sorted(by_type):
                if by_type[t] and len(picked) < PER_CORPUS:
                    picked.append(by_type[t].pop(rng.randrange(len(by_type[t]))))
        for q, pg in picked:
            items.append({"id": f"{short}-{q['query_id']}", "question": q["query"], "metric": "judge",
                          "reference_answer": q["answer"], "answerable": True, "evidence_groups": [[p] for p in pg],
                          "meta": {"corpus": short, "query_type": q["query_type_for_generation"],
                                   "content_type": list(q["content_type"] or [])}})
    common.write("vidore", docs, items)


if __name__ == "__main__":
    build()
