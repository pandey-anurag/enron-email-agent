"""
The ledger: one SQLite file recording every run, candidate and per-question result.
The dashboard and the Telegram report read from here. Trusted side only.
"""
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

PATH = Path(__file__).resolve().parent / "ledger.db"

SCHEMA = """
create table if not exists runs (
  id text primary key, benchmark text, kind text, started text, finished text,
  config text, notes text
);
create table if not exists candidates (
  id integer primary key autoincrement, run_id text, program_hash text, stage text, split text,
  score real, n integer, metrics text, flags text, code text, created text
);
create index if not exists idx_cand_run on candidates(run_id);
create index if not exists idx_cand_hash on candidates(program_hash);
create table if not exists qresults (
  candidate_id integer, qid text, split text, score real, facts_found integer, facts_total integer,
  evidence_retrieved integer, evidence_total integer, answer_chars integer, seconds real,
  llm_calls integer, calls text, error text, answer text
);
create index if not exists idx_q_cand on qresults(candidate_id);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect() -> sqlite3.Connection:
    con = sqlite3.connect(PATH, timeout=30)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


def start_run(run_id: str, benchmark: str, kind: str, config: dict | None = None, notes: str = "") -> None:
    with connect() as con:
        con.execute("insert or replace into runs values (?,?,?,?,?,?,?)",
                    (run_id, benchmark, kind, now(), None, json.dumps(config or {}), notes))


def finish_run(run_id: str) -> None:
    with connect() as con:
        con.execute("update runs set finished = ? where id = ?", (now(), run_id))


def record(run_id: str, program_hash: str, stage: str, split: str, score: float, n: int,
           metrics: dict, flags: dict, code: str, rows: list[dict]) -> int:
    with connect() as con:
        cur = con.execute(
            "insert into candidates (run_id, program_hash, stage, split, score, n, metrics, flags, code, created) "
            "values (?,?,?,?,?,?,?,?,?,?)",
            (run_id, program_hash, stage, split, score, n, json.dumps(metrics), json.dumps(flags), code, now()))
        cid = cur.lastrowid
        con.executemany(
            "insert into qresults values (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [(cid, r["id"], split, r["score"], r["facts_found"], r["facts_total"], r["evidence_retrieved"],
              r["evidence_total"], r["answer_chars"], r.get("seconds"), r.get("llm_calls"),
              json.dumps(r.get("calls", {})), r.get("error"), r.get("text", "")[:4000]) for r in rows])
        return cid


def stage_rows(program_hash: str, run_id: str, stage: str) -> list[dict]:
    with connect() as con:
        c = con.execute("select id from candidates where program_hash=? and run_id=? and stage=? order by id desc limit 1",
                        (program_hash, run_id, stage)).fetchone()
        if not c:
            return []
        return [dict(r) for r in con.execute("select * from qresults where candidate_id=?", (c["id"],))]
