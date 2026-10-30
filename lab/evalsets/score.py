"""
Scoring for every evalset (TRUSTED — reads gold; never runs inside the sandbox).

Two metrics, picked per question in gold.json:
  facts  share of key facts in the answer; a fact counts if any accepted wording appears as whole
         words after normalising case, punctuation and spacing ('Feb.  8' == 'feb 8')
  judge  Gemma grades the answer against the reference answer: correct 1, partial 0.5, incorrect 0.
         Used where gold is free text (FinanceBench explanations, ViDoRe, HERB 'content' questions)
         and for unanswerable questions, where only "the documents don't say" is correct.
Only the first MAX_ANSWER_CHARS of an answer are scored, so dumping text can't buy coverage.
Evidence recall: share of evidence groups with at least one id among the documents the harness saw.
"""
import json
import re

import ollama

JUDGE_MODEL = "gemma4:latest"
MAX_ANSWER_CHARS = 800
VERDICT = {"correct": 1.0, "partial": 0.5, "incorrect": 0.0}

JUDGE_SYSTEM = "You grade answers to questions about a company's documents. You are strict and consistent."
JUDGE_PROMPT = """Question: {question}

Reference answer: {reference}

Candidate answer: {answer}

Grade the candidate against the reference.
- correct: it gives all the key information in the reference. Wording, formatting and units may differ;
  numbers may differ by rounding (within 1%). Extra detail is fine unless it contradicts the reference.
- partial: it gives some of the key information but misses or gets wrong other parts.
- incorrect: it is wrong, contradicts the reference, misses the key information, or says it can't answer
  when the reference gives an answer.
{unanswerable}
Reply with JSON only: {{"verdict": "correct" | "partial" | "incorrect", "reason": "<one sentence>"}}"""
UNANSWERABLE = ("- This question can NOT be answered from the documents: the candidate is correct only if it says the "
                "information is not available / not found; any made-up answer is incorrect.\n")
ANSWERABLE = ("- This question HAS an answer in the documents (the reference). A candidate that says the information "
              "was not found, is not available, or can't be determined is incorrect.\n")


def norm(text: str) -> str:
    """Lowercase, punctuation to spaces, collapsed whitespace."""
    return " ".join(re.sub(r"[^\w]+", " ", text.lower()).split())


def has(normed_text: str, fact: str) -> bool:
    """Whole-word match on normalised text, so 'rice' doesn't count inside 'price'."""
    return re.search(rf"(?<!\w){re.escape(norm(fact))}(?!\w)", normed_text) is not None


def judge(question: str, reference: str, answer: str, answerable: bool = True) -> tuple[float, str]:
    if not answer.strip():
        return 0.0, "empty answer"
    resp = ollama.chat(model=JUDGE_MODEL, format="json", think=False,
                       options={"temperature": 0, "num_predict": 200, "num_ctx": 8192},
                       messages=[{"role": "system", "content": JUDGE_SYSTEM},
                                 {"role": "user", "content": JUDGE_PROMPT.format(
                                     question=question, reference=reference, answer=answer,
                                     unanswerable=ANSWERABLE if answerable else UNANSWERABLE)}])
    try:
        out = json.loads(resp["message"]["content"])
        return VERDICT[str(out["verdict"]).lower()], str(out.get("reason", ""))
    except (ValueError, KeyError):
        return 0.0, f"unparseable verdict: {resp['message']['content'][:120]}"


def score(g: dict, question: str, answer: str, seen_ids) -> dict:
    """g: one gold item. Returns score in [0, 1] plus diagnostics (no gold text, so safe to log)."""
    text = (answer or "")[:MAX_ANSWER_CHARS]
    found, total, reason = None, None, ""
    if g["metric"] == "facts":
        normed = norm(text)
        found = sum(any(has(normed, v) for v in g["variants"][f]) for f in g["key_facts"])
        total = len(g["key_facts"])
        value = found / total
    else:
        value, reason = judge(question, g["reference_answer"], text, g.get("answerable", True))
    seen = set(seen_ids or [])
    groups = g["evidence_groups"]
    return {
        "score": value,
        "metric": g["metric"],
        "facts_found": found,
        "facts_total": total,
        "judge_reason": reason,
        "evidence_retrieved": sum(1 for grp in groups if seen.intersection(grp)),
        "evidence_total": len(groups),
        "answer_chars": len(answer or ""),
    }


def feedback(qid: str, s: dict) -> str:
    """Leak-free one-line diagnosis: counts only, never gold text."""
    got = f"{s['facts_found']}/{s['facts_total']} facts" if s["metric"] == "facts" else f"judge {s['score']:.1f}"
    if s["evidence_total"] and s["evidence_retrieved"] < s["evidence_total"]:
        where = f"retrieval: {s['evidence_retrieved']}/{s['evidence_total']} needed sources seen"
    elif s["score"] < 1:
        where = "answering: sources seen, answer incomplete"
    else:
        where = "correct"
    long = f"; answer {s['answer_chars']} chars (first {MAX_ANSWER_CHARS} scored)" if s["answer_chars"] > MAX_ANSWER_CHARS else ""
    return f"{qid}: {got} | {where}{long}"
