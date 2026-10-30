"""
Control score: Gemma4 answers each question with exactly the gold source documents in its context.

No retrieval and no tools, so this is the ceiling for any Gemma harness on that evalset. The gap
from a harness to the control is retrieval/orchestration loss; the gap from the control to 100%
is reading/answering loss. With --clean (evalsets whose corpus is noisy OCR, e.g. ohr) the
documents are the human-verified text instead: control vs control-clean is what bad scans cost.

    lab/.venv/bin/python -m lab.evalsets.control [--evalset NAME|all] [--clean] [--no-langsmith]
"""
import argparse

import ollama

from lab.evalsets import common
from lab.evalsets.run import run

MODEL = "gemma4:latest"
OPTIONS = {"temperature": 0, "num_predict": 1024, "num_ctx": 16384}  # same as the harness task model
SYSTEM = "You answer questions about a company's documents, using only the documents you are given."
PROMPT = """{documents}

Question: {question}

Answer briefly and directly. Quote the exact words, names, numbers or ids from the documents that
answer each part of the question. If the documents don't contain the answer, say so."""


def contender(clean: bool):
    cache = {}

    def answer(name: str, qid: str, question: str) -> dict:
        if name not in cache:
            cache[name] = (common.load_docs(name, clean=clean), common.load_gold(name))
        docs, gold = cache[name]
        g = gold[qid]
        ids = [grp[0] for grp in g["evidence_groups"]] + g.get("control_ids", [])
        context = "\n\n".join(f"=== Document {i}: {docs[d]['title']} ===\n{docs[d]['text'].strip()}"
                              for i, d in enumerate(ids, 1))
        resp = ollama.chat(model=MODEL, think=False, options=OPTIONS,
                           messages=[{"role": "system", "content": SYSTEM},
                                     {"role": "user", "content": PROMPT.format(documents=context, question=question)}])
        text = resp["message"]["content"]
        return {"text": text, "doc_ids": ids, "calls": {"llm": 1}, "llm_calls": 1,
                "error": None if text.strip() else "EMPTY_RESPONSE"}
    return answer


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--evalset", default="all")
    ap.add_argument("--clean", action="store_true", help="use verified text where the corpus is noisy OCR")
    ap.add_argument("--no-langsmith", action="store_true")
    a = ap.parse_args()
    names = common.evalsets() if a.evalset == "all" else [a.evalset]
    if a.clean:
        names = [n for n in names if (common.DATA / n / "docs_clean.jsonl").exists()]
    name_tag = "control-clean" if a.clean else "control"
    summary = {}
    for name in names:
        summary[name] = run(name, name_tag, contender(a.clean), {"model": MODEL, "context": "gold sources only",
                                                                  "clean_text": a.clean, "prompt": PROMPT},
                            langsmith=not a.no_langsmith)
    print("\n" + "\n".join(f"{n:12} train {r['train']['score']:6.1%}  held-out {r['heldout']['score']:6.1%}"
                           for n, r in summary.items()))


if __name__ == "__main__":
    main()
