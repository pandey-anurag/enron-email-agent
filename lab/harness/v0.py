"""
Harness v0 — the generic baseline every later version must beat on all evalsets.

Plain hybrid RAG: vector search + BM25 on the question, fused by reciprocal rank, top K documents
into one Gemma call. No planning, no graph, no memory, nothing dataset-specific.

Contract (fixed): `answer(question: str, tools) -> dict` returning {"text": str, "doc_ids": list[str]}.
"""
K = 8
PER_DOC = 3000  # chars per document in the prompt

SYSTEM = "You answer questions about a company's documents, using only the documents you are given."
PROMPT = """{documents}

Question: {question}

Answer briefly and directly. Quote the exact words, names, numbers or ids from the documents that
answer each part of the question. If the documents don't contain the answer, say so."""


def retrieve(question, tools, k=K):
    ranked = {}
    for hits in (tools.search(question, k=20), tools.keyword(question, k=20)):
        for rank, d in enumerate(hits):
            ranked.setdefault(d["id"], [d, 0.0])[1] += 1 / (60 + rank)  # reciprocal rank fusion
    return [d for d, _ in sorted(ranked.values(), key=lambda x: -x[1])[:k]]


def answer(question, tools):
    docs = retrieve(question, tools)
    context = "\n\n".join(f"=== Document {i}: {d['title']} ===\n{d['text'][:PER_DOC].strip()}"
                          for i, d in enumerate(docs, 1)) or "[no documents]"
    text = tools.llm(SYSTEM, PROMPT.format(documents=context, question=question), max_tokens=1024)
    return {"text": text, "doc_ids": [d["id"] for d in docs]}
