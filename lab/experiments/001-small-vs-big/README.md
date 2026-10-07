# Experiment 001 — Small vs Big

**Question:** Can an 8B model with a good harness beat a 32.8B model with none, on the same laptop?

**Why it matters (the sales pitch in one line):** if the harness matters more than model size,
regulated teams can run AI on hardware they already own.

## Setup

| | Small | Big |
|---|---|---|
| Model | `gemma4:latest` (8.0B, Q4_K_M) | `qwen3:32b` (32.8B, Q4_K_M) |
| Hardware | Apple M5 Pro, 64 GB, fully local | same |

| Mode | What it does |
|---|---|
| naive | One vector search with the raw question, top-10 emails, one LLM call. What most "chat with your docs" demos do. |
| harness | `agents/email_triage/agent.py`: plan → retrieve (FAISS + SQL date filter + thread expansion + mailbox dedup) → synthesize → extract |

**Eval:** 21 multi-hop questions over the Enron corpus (`agents/eval/dataset_v2.py`).
Score = share of required key facts present in the answer (substring match, no LLM judge).
Runner: `lab/runner.py`. Results: `lab/results/index.jsonl`.

## Stages

| # | Stage | Output | Post |
|---|---|---|---|
| 1 | Baseline 2x2 — {small, big} x {naive, harness} | Four scores, seconds per answer | The challenge + the 2x2 grid |
| 2 | Failure analysis — which questions does small+harness miss, and why | Failure categories with counts | "Where the small model breaks" |
| 3 | Overnight self-improvement — the operator edits only the harness, keeps changes that raise the score | Score per night, kept/reverted log | "I went to sleep. My AI rewrote its own harness." |
| 4 | Anti-cheat — prove the gains are not memorised answers (held-out questions, leak check) | Held-out score | "How we stop the AI from cheating its own test" |
| 5 | Rematch — final small+harness vs big-naive and big-harness, plus speed and memory | Final scoreboard | The verdict |

## Rules (the referee)

- The operator may edit **only** `agents/email_triage/agent.py`.
- It may never edit `lab/runner.py`, `agents/eval/`, `lab/results/`, or `lab/bin/guard.sh`.
- No question-specific text: no names, phrases or facts from the eval may appear in a prompt.
  `lab/bin/guard.sh` rejects any change whose diff contains a key fact.
- A change is kept only if the full 21-question score is strictly higher than the best so far.
