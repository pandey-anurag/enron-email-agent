"""
OHR-Bench (opendatalab, ICCV 2025, CC-BY-4.0): real PDF pages, many scanned, with human-verified
text per page plus the same text after real OCR errors. Enterprise domains only (administration,
finance, law, manual). The corpus is every page of those domains as a mid-quality OCR pipeline
would read it (MinerU, moderate noise); docs_clean.jsonl holds the verified text, so the control
can run on both and the gap is what bad scans cost. ~50 questions, stratified by domain and
evidence type (text, table, chart, reading order, multi), judge-scored.

    lab/.venv/bin/python -m lab.evalsets.ohr
"""
import collections
import json
import random

import pyarrow.parquet as pq

from lab.evalsets import common

RAW = common.DATA / "raw" / "ohr"
DOMAINS = ("administration", "finance", "law", "manual")
NOISY = "semantic_noise_MinerU_moderate"
PER_DOMAIN = 13
SEED = 7


def build() -> None:
    pages = pq.read_table(RAW / "OHR-Bench_v2.parquet", columns=["domain", "doc_name", "page_idx", "gt_text", NOISY]).to_pylist()
    pages = [p for p in pages if p["domain"] in DOMAINS]
    docs, clean = [], {}
    for p in pages:
        pid = f"{p['doc_name']}#p{p['page_idx']}"
        docs.append({"id": pid, "title": f"{p['doc_name'].split('/')[-1]} page {p['page_idx'] + 1}", "text": p[NOISY] or "",
                     "meta": {"type": "scanned_page", "domain": p["domain"], "doc": p["doc_name"], "page": p["page_idx"]}})
        clean[pid] = p["gt_text"] or ""
    have = set(clean)
    qa = [q for q in json.load(open(RAW / "qas_v2.json"))
          if q["doc_type"] in DOMAINS and q["evidence_source"] != "formula"]
    rng = random.Random(SEED)
    items = []
    for dom in DOMAINS:
        by_src = collections.defaultdict(list)
        for q in qa:
            if q["doc_type"] == dom:
                by_src[q["evidence_source"]].append(q)
        picked = []
        while len(picked) < PER_DOMAIN and any(by_src.values()):  # round-robin over evidence types
            for src in sorted(by_src):
                if by_src[src] and len(picked) < PER_DOMAIN:
                    picked.append(by_src[src].pop(rng.randrange(len(by_src[src]))))
        for q in picked:
            nums = q["evidence_page_no"] if isinstance(q["evidence_page_no"], list) else [q["evidence_page_no"]]
            groups = [[f"{q['doc_name']}#p{n}"] for n in nums]
            if not all(g[0] in have for g in groups):
                continue
            items.append({"id": q["ID"][:8], "question": q["questions"], "metric": "judge",
                          "reference_answer": str(q["answers"]), "answerable": True, "evidence_groups": groups,
                          "meta": {"domain": dom, "evidence_source": q["evidence_source"], "answer_form": q["answer_form"]}})
    common.write("ohr", docs, items, clean=clean)


if __name__ == "__main__":
    build()
