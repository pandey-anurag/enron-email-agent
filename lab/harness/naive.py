"""Naive baseline: one vector search with the raw question, top-10 documents, one model call.
What most "chat with your docs" demos do. Not evolved — used as the comparison floor."""


def answer(question, tools):
    docs = tools.search(question, k=10)
    context = "\n\n---\n\n".join(
        f"[{d['date']}] From: {d['author']}\nSubject: {d['title']}\n{d['text'][:1200]}" for d in docs)
    text = tools.llm(
        "Answer the question using only the documents. Be specific: include names, organisations, "
        "dates and exact phrases. If the documents do not contain the answer, say NOT FOUND.",
        f"Question: {question}\n\nDocuments:\n\n{context}", max_tokens=512)
    return {"text": text, "doc_ids": [d["id"] for d in docs]}
