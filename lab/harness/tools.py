"""
Generic toolbox: the same tools over any evalset's corpus (lab/data/<name>/docs.jsonl).

Nothing here knows the dataset, the questions or the answers; a harness gets `tools` and calls
these. Indexes are built from docs.jsonl alone:
  vector   nomic-embed-text over title + text (lab/data/<name>/index/, built once by build_index)
  keyword  BM25 over title + text (built in memory at load)
  metadata filters on doc meta (type, author, date, doc, ...)

    lab/.venv/bin/python -m lab.harness.tools <evalset>|all     # build the vector index
"""
import copy
import json
import re
import sys

import faiss
import numpy as np
import ollama
from rank_bm25 import BM25Okapi

from lab.evalsets import common

TASK_MODEL = "gemma4:latest"
EMBED_MODEL = "nomic-embed-text"
EMBED_CHARS = 4000  # nomic's 2k-token window; longer pages are cut (chunking is a harness job)
MAX_TEXT = 6000     # text returned per document


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def build_index(name: str, batch: int = 64) -> None:
    out = common.DATA / name / "index"
    if (out / "emb.npy").exists():
        print(f"{name}: index exists")
        return
    docs = list(common.load_docs(name).values())
    vecs = []
    for i in range(0, len(docs), batch):
        chunk = [f"search_document: {d['title']}\n{d['text']}"[:EMBED_CHARS] for d in docs[i:i + batch]]
        vecs += ollama.embed(model=EMBED_MODEL, input=chunk)["embeddings"]
        print(f"\r{name}: embedded {min(i + batch, len(docs))}/{len(docs)}", end="", flush=True)
    out.mkdir(exist_ok=True)
    emb = np.array(vecs, dtype=np.float32)
    faiss.normalize_L2(emb)
    np.save(out / "emb.npy", emb)
    (out / "ids.json").write_text(json.dumps([d["id"] for d in docs]))
    print(f"\n{name}: index {emb.shape} -> {out}")


class Tools:
    """The toolbox handed to `answer(question, tools)`. Every returned doc id is logged in `self.seen`."""

    def __init__(self, name: str):
        self.name = name
        self.docs = common.load_docs(name)
        self.ids = json.loads((common.DATA / name / "index" / "ids.json").read_text())
        emb = np.load(common.DATA / name / "index" / "emb.npy")
        self.index = faiss.IndexFlatIP(emb.shape[1])
        self.index.add(emb)
        self.bm25_ids = list(self.docs)
        self.bm25 = BM25Okapi([_tokens(f"{d['title']} {d['text']}") for d in self.docs.values()])
        self.seen: set[str] = set()
        self.calls: list[str] = []
        self.llm_calls = 0

    def fork(self) -> "Tools":
        """A per-question view sharing the loaded indexes, with its own call log."""
        t = copy.copy(self)
        t.seen, t.calls, t.llm_calls = set(), [], 0
        return t

    def _out(self, ids) -> list[dict]:
        res = []
        for i in ids:
            d = self.docs[i]
            self.seen.add(i)
            res.append({"id": i, "title": d["title"], "text": d["text"][:MAX_TEXT], "meta": d["meta"]})
        return res

    # -- retrieval -------------------------------------------------------------

    def search(self, query: str, k: int = 10) -> list[dict]:
        """Semantic (vector) search. Up to k documents, best first."""
        self.calls.append("search")
        vec = np.array(ollama.embed(model=EMBED_MODEL, input=f"search_query: {query}"[:2000])["embeddings"],
                       dtype=np.float32)
        faiss.normalize_L2(vec)
        _, idx = self.index.search(vec, min(k, 50))
        return self._out(self.ids[i] for i in idx[0] if i >= 0)

    def keyword(self, query: str, k: int = 10) -> list[dict]:
        """Exact-word BM25 search over title and text. Good for names, ids, codes, numbers, rare terms."""
        self.calls.append("keyword")
        terms = _tokens(query)
        if not terms:
            return []
        scores = self.bm25.get_scores(terms)
        top = np.argsort(-scores)[:min(k, 50)]
        return self._out(self.bm25_ids[i] for i in top if scores[i] > 0)

    def find(self, limit: int = 20, title_contains: str = None, text_contains: str = None, **meta) -> list[dict]:
        """Metadata filter: meta fields by substring (e.g. type='email', author='kaminski', doc='AMD_2022'),
        plus title/text substring. Case-insensitive."""
        self.calls.append("find")
        want = {k: str(v).lower() for k, v in meta.items() if v is not None}
        out = []
        for i, d in self.docs.items():
            if title_contains and title_contains.lower() not in d["title"].lower():
                continue
            if text_contains and text_contains.lower() not in d["text"].lower():
                continue
            if all(v in str(d["meta"].get(k, "")).lower() for k, v in want.items()):
                out.append(i)
                if len(out) >= limit:
                    break
        return self._out(out)

    def get(self, doc_id: str) -> dict | None:
        """One document by id."""
        self.calls.append("get")
        return self._out([doc_id])[0] if doc_id in self.docs else None

    def meta_fields(self) -> dict[str, list[str]]:
        """Which meta fields this corpus has, with a few example values (cheap; for planning filters)."""
        fields = {}
        for d in list(self.docs.values())[:500]:
            for k, v in d["meta"].items():
                vals = fields.setdefault(k, [])
                if len(vals) < 5 and str(v)[:40] not in vals:
                    vals.append(str(v)[:40])
        return fields

    # -- the task model --------------------------------------------------------

    def llm(self, system: str, user: str, max_tokens: int = 1024, json_mode: bool = False) -> str:
        """Call the task model (gemma4 8B, fixed). Returns the reply text."""
        self.calls.append("llm")
        self.llm_calls += 1
        resp = ollama.chat(model=TASK_MODEL, think=False, format="json" if json_mode else None,
                           messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                           options={"temperature": 0, "num_predict": max_tokens, "num_ctx": 16384})
        return resp["message"]["content"]


if __name__ == "__main__":
    for n in (common.evalsets() if sys.argv[1] == "all" else sys.argv[1:]):
        build_index(n)
