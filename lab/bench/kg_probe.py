"""
Probe: is GLiNER2 (no LLM) good enough to build the knowledge-graph layer on?

Per evalset: extract entities from the gold evidence docs of the train questions plus random docs
(~200 docs), and from the questions themselves. Reports
  speed        docs/s and chars/s, and the projected time to index the whole corpus
  linkability  share of question entities that also appear among the entities of that question's
               gold docs — i.e. could a graph hop from the question to its evidence at all
  samples      a few docs with what was extracted

    lab/.venv/bin/python -m lab.bench.kg_probe [evalset ...] [--docs 200]
"""
import argparse
import collections
import json
import random
import re
import time

from lab.evalsets import common

MODEL = "fastino/gliner2-base-v1"
# One generic enterprise schema for every corpus — nothing dataset-specific.
LABELS = ["person", "organization", "product", "project", "team", "job title", "location", "date",
          "money amount", "financial metric", "document", "event", "technology", "identifier"]
THRESHOLD = 0.4


def norm(s: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", s.lower()))


def flat(result: dict) -> list[tuple[str, str]]:
    """GLiNER2 result -> [(label, text)], deduped."""
    out = []
    for label, spans in result.get("entities", {}).items():
        for s in spans:
            t = s["text"] if isinstance(s, dict) else s
            if norm(t) and (label, t) not in out:
                out.append((label, t))
    return out


def matches(q: str, doc_ents: set[str]) -> bool:
    """A question entity is linked if some doc entity equals it or contains / is contained by it
    (token-level, so 'Kaminski' links to 'Vince Kaminski')."""
    qt = set(q.split())
    return any(q == d or qt <= set(d.split()) or set(d.split()) <= qt for d in doc_ents if d)


def probe(name: str, model, n_docs: int) -> dict:
    docs = common.load_docs(name)
    gold = json.loads((common.DATA / name / "gold.json").read_text())
    qs = {q["id"]: q["question"] for q in json.loads((common.DATA / name / "questions_train.json").read_text())}
    ev = {qid: [i for grp in gold[qid]["evidence_groups"] for i in grp if i in docs]
          for qid in qs if qid in gold and gold[qid]["answerable"]}
    ev = {k: v for k, v in ev.items() if v}

    sample = list(dict.fromkeys(i for v in ev.values() for i in v))[:n_docs]
    rest = [i for i in docs if i not in set(sample)]
    random.Random(0).shuffle(rest)
    sample += rest[:max(0, n_docs - len(sample))]

    texts = [f"{docs[i]['title']}\n{docs[i]['text']}" for i in sample]
    t0 = time.time()
    res = model.batch_extract_entities_long(texts, LABELS, batch_size=8, threshold=THRESHOLD)
    secs = time.time() - t0
    ents = {i: flat(r) for i, r in zip(sample, res)}

    qres = model.batch_extract_entities(list(qs.values()), LABELS, batch_size=8, threshold=THRESHOLD)
    qents = {qid: flat(r) for qid, r in zip(qs, qres)}

    linked = total = q_full = q_any = q_none = 0
    for qid, ids in ev.items():
        de = {norm(t) for i in ids if i in ents for _, t in ents[i]}
        qe = [norm(t) for _, t in qents[qid]]
        if not qe or not any(i in ents for i in ids):
            continue
        hit = [matches(q, de) for q in qe]
        linked, total = linked + sum(hit), total + len(hit)
        q_full += all(hit)
        q_any += any(hit)
        q_none += not any(hit)

    chars = sum(map(len, texts))
    labels = collections.Counter(l for e in ents.values() for l, _ in e)
    return {
        "evalset": name, "docs": len(sample), "secs": secs, "docs_per_s": len(sample) / secs,
        "chars_per_s": chars / secs,
        "projected_full_min": sum(len(d["title"]) + len(d["text"]) for d in docs.values()) / (chars / secs) / 60,
        "ents_per_doc": sum(map(len, ents.values())) / len(ents),
        "empty_docs": sum(not e for e in ents.values()),
        "labels": dict(labels.most_common()),
        "q_with_ents": sum(bool(v) for v in qents.values()), "questions": len(qents),
        "entity_link_rate": linked / total if total else None,
        "q_fully_linked": q_full, "q_partly_linked": q_any - q_full, "q_unlinked": q_none,
        "q_scored": q_full + q_none + (q_any - q_full),
        "samples": [{"id": i, "type": docs[i]["meta"].get("type"), "text": docs[i]["text"][:300],
                     "entities": ents[i][:25]} for i in sample[:2] + sample[-2:]],
        "question_samples": [{"q": qs[q], "entities": qents[q],
                              "linked": [norm(t) for _, t in qents[q] if matches(norm(t), {norm(x) for i in ev[q] if i in ents for _, x in ents[i]})]}
                             for q in list(ev)[:4]],
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("evalsets", nargs="*")
    ap.add_argument("--docs", type=int, default=200)
    a = ap.parse_args()
    from gliner2 import GLiNER2
    t0 = time.time()
    model = GLiNER2.from_pretrained(MODEL)
    print(f"loaded {MODEL} in {time.time() - t0:.0f}s", flush=True)
    out = common.DATA.parent / "runs" / "kg_probe"
    out.mkdir(parents=True, exist_ok=True)
    for name in a.evalsets or common.evalsets():
        r = probe(name, model, a.docs)
        (out / f"{name}.json").write_text(json.dumps(r, indent=1, ensure_ascii=False))
        print(f"{name:12s} {r['docs_per_s']:5.1f} docs/s  full corpus ~{r['projected_full_min']:5.0f} min  "
              f"{r['ents_per_doc']:4.1f} ents/doc  empty {r['empty_docs']:3d}  "
              f"link rate {r['entity_link_rate'] or 0:.0%}  questions full/part/none "
              f"{r['q_fully_linked']}/{r['q_partly_linked']}/{r['q_unlinked']}", flush=True)


if __name__ == "__main__":
    main()
