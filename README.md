# Enron Email Triage Agent

A local RAG + graph-search system that lets you ask natural-language questions over the Enron email corpus and get precise, evidence-backed answers.

Built entirely on open-source, local inference — no cloud LLM calls. Uses **Ollama** (gemma4, nomic-embed-text), **FAISS**, **NetworkX**, and **LangGraph**.

---

## What it does

Ask a question like:

> *"Two separate EPRM-related emails arrived in Kaminski's inbox. Li Sun forwarded a conference presentation from an accounting firm. What firm was it, and what company did Chris Strickland work for?"*

The agent:
1. **Plans** — decomposes the question into targeted search queries (and extracts date/sender metadata when present)
2. **Retrieves** — runs FAISS vector search + SQL date-filter, deduplicates Enron mailbox copies, expands thread siblings via the graph
3. **Synthesizes** — copies exact relevant passages from the retrieved emails
4. **Extracts** — consolidates into a final answer

Evaluated at **89% average fact coverage** on a 15-question multi-hop benchmark (LangSmith).

---

## Architecture

```
┌─────────────────────────────────────────────────────────┐
│                      FastAPI (port 8000)                 │
│  /graph/search   — FAISS vector search (nomic-embed)    │
│  /mail/messages  — SQLite full-text + date filter        │
│  /graph/email/*  — NetworkX graph traversal             │
└────────────────────────┬────────────────────────────────┘
                         │ HTTP
┌────────────────────────▼────────────────────────────────┐
│               LangGraph Agent  (agents/)                 │
│   plan → retrieve → synthesize → extract                 │
│   Model: gemma4:latest via Ollama                        │
└─────────────────────────────────────────────────────────┘
```

**Data layer (`api/` + `db/`):**
- SQLite (`metadata.db`) — 6,114 emails from the Enron corpus with FTS5 full-text index
- FAISS index (`graph/faiss_v3.index`) — 768-dim embeddings via `nomic-embed-text` with `search_document:` prefix; forward chains stripped before embedding
- NetworkX DiGraph (`graph/graph.json`) — Person and Email nodes, SENT/RECEIVED/IN_THREAD edges

**Agent (`agents/`):**
- LangGraph pipeline with four nodes: `plan`, `retrieve`, `synthesize`, `extract`
- Planner extracts date + sender metadata when the question is temporally specific, triggering a SQL metadata lookup alongside FAISS
- Body-fingerprint deduplication collapses Enron mailbox copies (same email stored once per recipient folder)

---

## Prerequisites

- Python 3.11+
- [Ollama](https://ollama.com) running locally
- The Enron email corpus (kaminski-v mailbox from the CMU dataset)

Pull the required models:

```bash
ollama pull nomic-embed-text
ollama pull gemma4
```

---

## Setup

### 1. Data layer

```bash
cd seekcurve          # this repo root
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

# Ingest the Enron corpus into SQLite
python db/ingest_enron.py --maildir /path/to/enron/maildir

# Build the NetworkX graph
python db/build_graph_v2.py

# Build the FAISS vector index (strips forward chains, uses search_document: prefix)
python db/build_index_v3.py

# Start the API
uvicorn api.main:app --port 8000
```

The dataset browser UI is available at `http://localhost:8000`.

### 2. Agent

```bash
cd agents
cp .env.example .env
# Fill in LANGCHAIN_API_KEY (from smith.langchain.com) and verify OLLAMA_BASE_URL

pip install -e ".[dev]"
```

---

## Running the agent

```bash
cd seekcurve          # API must be running on port 8000

cd agents
PYTHONPATH=. python -m email_triage.agent
```

Or run interactively via LangGraph Studio (`langgraph dev`).

---

## Evaluation

Benchmarked on a 15-question multi-hop dataset (`agents/eval/dataset_v2.py`) pushed to LangSmith. Questions require cross-referencing 2–3 emails, thread traversal, and sender-network reasoning.

```bash
cd agents

# Run with LLM-as-judge scoring (gemma4 checks semantic fact coverage)
PYTHONPATH=. python -m eval.run_eval --prefix "my-experiment" --llm-judge

# Debug retrieval: show FAISS rank of target emails for failing questions
PYTHONPATH=. python -m eval.rank_check

# Full diagnostic: run agent on all questions, show answer + source emails side by side
PYTHONPATH=. python -m eval.diagnose --only-failing
```

**Current benchmark results:**

| Experiment | Passed | Avg score | Key change |
|---|---|---|---|
| Substring baseline | 7/15 | 0.69 | — |
| LLM-as-judge | 9/15 | 0.77 | Semantic evaluator |
| FAISS v3 index | 9/15 | 0.77 | nomic prefixes + chain stripping |
| Dedup fix | 11/14 | 0.89 | Collapse Enron mailbox copies |
| To: field + date filter | **12/14** | **0.89** | Recipients in context, SQL date lookup |

---

## Project structure

```
seekcurve/
  api/
    main.py               — FastAPI app
    routers/
      graph.py            — FAISS search + NetworkX traversal
      mail.py             — Enron mail API (FTS5, date filter, graph endpoints)
      db.py               — Raw SQL query endpoint
      emails.py, chats.py, files.py
  db/
    ingest_enron.py       — Parse + load Enron maildir into SQLite
    build_graph_v2.py     — Build NetworkX graph from mail_messages
    build_index_v3.py     — Build FAISS index (chain-stripped, nomic prefixes)
    schema.sql            — SQLite schema (mail_messages, FTS5, graph tables)
  mcp_server/
    server.py             — MCP server wrapping the FastAPI data layer
  agents/
    email_triage/
      agent.py            — LangGraph pipeline (plan→retrieve→synthesize→extract)
    eval/
      run_eval.py         — LangSmith evaluation runner
      dataset_v2.py       — 15-question multi-hop benchmark
      diagnose.py         — Per-question diagnostic with source email bodies
      rank_check.py       — FAISS rank diagnostic for failing questions
    shared/
      llm.py              — Ollama LLM factory + token/s metrics callback
```

---

## Key design decisions

**Why FAISS over pure FTS5?** Vector similarity finds semantically related emails even when exact keywords differ. FTS5 is used as a complementary date-filter path for temporally-specific queries.

**Why strip forward chains before embedding?** Enron emails often forward long reply chains. Embedding the full chain buries the author's actual words in noise. We strip everything after the first forwarding header (keeping the chain only if the author wrote fewer than 60 meaningful characters).

**Why deduplicate?** The Enron corpus stores one copy per recipient mailbox. The same email sent to 5 people appears 5 times in the dataset with different UUIDs. Without dedup, one email consumes 5 FAISS result slots, pushing genuinely different emails past the retrieval cutoff.

**Why two LLM passes (synthesize + extract)?** The first pass (synthesize) marks relevant passages by copying them verbatim. The second pass (extract) consolidates. This reduces hallucination — the extract node only sees text that was already lifted from real emails, making fabrication structurally harder.
