"""
Lab dashboard: reads the ledger and serves one page.

    lab/.venv/bin/uvicorn lab.dashboard.app:app --port 8600     (from the repo root)
    open http://localhost:8600
"""
import difflib
import json
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

from lab import ledger

app = FastAPI()
HERE = Path(__file__).resolve().parent
LAB = HERE.parent


def _rows(sql, *args):
    with ledger.connect() as con:
        return [dict(r) for r in con.execute(sql, args)]


@app.get("/")
def index():
    return FileResponse(HERE / "index.html")


@app.get("/api/runs")
def runs():
    return _rows("select r.*, (select count(*) from candidates c where c.run_id = r.id) as n_candidates "
                 "from runs r order by started desc")


@app.get("/api/run/{run_id}")
def run(run_id: str):
    cands = _rows("select id, program_hash, stage, split, score, n, metrics, flags, created "
                  "from candidates where run_id = ? order by id", run_id)
    for c in cands:
        c["metrics"], c["flags"] = json.loads(c["metrics"] or "{}"), json.loads(c["flags"] or "{}")
    return {"run": (_rows("select * from runs where id = ?", run_id) or [None])[0], "candidates": cands}


@app.get("/api/candidate/{cid}")
def candidate(cid: int):
    c = (_rows("select * from candidates where id = ?", cid) or [None])[0]
    if not c:
        raise HTTPException(404)
    first = _rows("select code from candidates where run_id = ? and code is not null order by id limit 1", c["run_id"])
    base = first[0]["code"] if first else ""
    c["diff"] = "\n".join(difflib.unified_diff(base.splitlines(), (c["code"] or "").splitlines(),
                                               "seed", f"candidate {cid}", lineterm="", n=2))
    c["metrics"], c["flags"] = json.loads(c["metrics"] or "{}"), json.loads(c["flags"] or "{}")
    c["questions"] = _rows("select * from qresults where candidate_id = ? order by qid", cid)
    return c


@app.get("/api/questions/{run_id}")
def questions(run_id: str):
    bench = (_rows("select benchmark from runs where id = ?", run_id) or [{"benchmark": "enron"}])[0]["benchmark"]
    gold_path = LAB / "data" / bench / "gold.json"
    gold = json.loads(gold_path.read_text()) if gold_path.exists() else {}
    qtext = {}
    for split in ("train", "heldout"):
        p = LAB / "data" / bench / f"questions_{split}.json"
        if p.exists():
            qtext.update({q["id"]: q["question"] for q in json.loads(p.read_text())})
    res = _rows("select q.*, c.stage, c.program_hash from qresults q join candidates c on c.id = q.candidate_id "
                "where c.run_id = ? order by q.qid, q.candidate_id", run_id)
    out = {}
    for r in res:
        q = out.setdefault(r["qid"], {"qid": r["qid"], "question": qtext.get(r["qid"], ""),
                                      "gold": gold.get(r["qid"], {}), "attempts": []})
        q["attempts"].append(r)
    return list(out.values())
