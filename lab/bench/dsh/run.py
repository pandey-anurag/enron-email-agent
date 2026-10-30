"""
Evaluate DeepSeek Harness (dsh, headless profile) with Gemma4 on the Enron questions.

dsh is used as-is: its own agent loop and fs tools (glob / grep / read) over a folder with one
text file per email (<email id>.txt). Only Gemma is loaded, no evolution. Answers are scored
here with the same gold.score as every other contender and written to the ledger.

    caffeinate -i lab/.venv/bin/python -m lab.bench.dsh.run [--split train|heldout|all] [--limit N] [--run-id ID]
"""
import argparse
import json
import os
import re
import shutil
import signal
import sqlite3
import subprocess
import time
from datetime import datetime
from pathlib import Path

from lab import ledger
from lab.bench.enron import gold as G

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
REPO = LAB.parent
WORK = Path("/private/tmp/lab-dsh-enron")  # outside ~/labs, which the sandbox cannot read
EMAILS = WORK / "emails"
TIMEOUT = 240  # seconds per attempt
ID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")

# Paths are written without "./": dsh's glob/grep run on ripgrep, which matches nothing for "./emails/*",
# and Gemma copies the path style from the prompt.
PROMPT = """The folder emails/ holds {n} emails from a company mailbox, one file per email named <email id>.txt.
Each file starts with From / To / Cc / Date / Subject headers, then the body.
Answer the question below using only these emails. Facts may be spread across several emails.
Use grep (its pattern is a regular expression, e.g. "Kaminski|Castro", with path "emails") to find
relevant emails, then read them. Don't list the whole folder: it is too large.
Reply with a short, direct answer that quotes the exact facts, then list the email file names you used.

Question: {question}"""


def export_corpus() -> int:
    """Write every email as <id>.txt once; reused across runs."""
    if EMAILS.exists() and any(EMAILS.iterdir()):
        return sum(1 for _ in EMAILS.iterdir())
    EMAILS.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(f"file:{REPO / 'metadata.db'}?mode=ro", uri=True)
    n = 0
    for id_, frm, to, cc, date, subj, body in db.execute(
            "select id, from_addr, to_addrs, cc_addrs, date, subject, body from mail_messages"):
        to = ", ".join(json.loads(to or "[]"))
        cc = ", ".join(json.loads(cc or "[]"))
        (EMAILS / f"{id_}.txt").write_text(
            f"From: {frm or ''}\nTo: {to}\nCc: {cc}\nDate: {date or ''}\nSubject: {subj or ''}\n\n{body or ''}\n")
        n += 1
    return n


ATTEMPTS = 3  # Gemma sometimes emits an empty turn and dsh ends the run (EMPTY_RESPONSE); retry fresh
# Each retry is a new run of the same task (fresh sampling); the first attempt that finishes cleanly is the answer.
# Run under `caffeinate -i`: on battery the Mac idle-sleeps mid-eval, and timeouts don't advance while asleep.


def _dsh(task: str) -> tuple[str, str | None]:
    patch = WORK / "gemma.patch.yml"
    shutil.copy(HERE / "gemma.patch.yml", patch)
    cmd = ["sandbox-exec", "-f", str(HERE / "dsh.sb"), "-D", f"HOME={Path.home()}", "-D", f"WORK={WORK}",
           "dsh", "--profile", "headless", "--patch", str(patch), "--json", task]
    # own process group: on timeout kill dsh too, not just sandbox-exec, or its open stdout pipe blocks us
    p = subprocess.Popen(cmd, cwd=WORK, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                         start_new_session=True,
                         env={**os.environ, "DSH_PERMISSION_MODE": "read-only"})  # a trimmed env breaks rg launch
    try:
        out, err = p.communicate(timeout=TIMEOUT)
        return out, (err[-500:] if p.returncode else None)
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGKILL)
        out, _ = p.communicate()
        return out, "timeout"


def _parse(out: str) -> dict:
    text, seen, calls, steps, clean = "", set(), {}, 0, False
    for line in out.splitlines():
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        kind = ev.get("type")
        if kind == "tool_call":
            calls[ev["tool"]] = calls.get(ev["tool"], 0) + 1
        elif kind == "tool_result" and ev.get("status") == "completed":
            seen.update(ID_RE.findall(str(ev.get("result", ""))))
        elif kind == "status" and ev.get("phase") == "step_start":
            steps += 1
        elif kind == "status" and ev.get("phase") == "turn_end":
            clean = ev.get("reason", {}).get("kind") == "completed"
        elif kind == "final" and ev.get("text"):
            text = ev["text"]
    return {"text": text, "seen": seen, "calls": calls, "steps": steps, "clean": clean}


def ask(question: str, n_emails: int, log: Path | None = None) -> dict:
    """One question through sandboxed dsh headless; returns answer text, seen doc ids, tool counts."""
    t0, raw, tries = time.time(), [], []
    for _ in range(ATTEMPTS):
        out, err = _dsh(PROMPT.format(n=n_emails, question=question))
        raw.append(out + (f"\n# stderr\n{err}" if err else ""))
        tries.append({**_parse(out), "err": err})
        if tries[-1]["clean"]:
            break
    if log:
        log.write_text("\n# --- retry (fresh run) ---\n".join(raw))
    pick = tries[-1]
    calls = {}
    for t in tries:
        for k, v in t["calls"].items():
            calls[k] = calls.get(k, 0) + v
    calls["_attempts"] = len(tries)
    return {"text": pick["text"], "doc_ids": sorted(pick["seen"]), "calls": calls,
            "llm_calls": sum(t["steps"] for t in tries), "seconds": round(time.time() - t0, 1),
            "error": None if pick["clean"] else (pick["err"] or "EMPTY_RESPONSE")}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="all", choices=["train", "heldout", "all"])
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--run-id", default=f"dsh-gemma-{datetime.now():%Y%m%d-%H%M}")
    a = ap.parse_args()

    n_emails = export_corpus()
    gold = G.load_gold()
    splits = ["train", "heldout"] if a.split == "all" else [a.split]
    ledger.start_run(a.run_id, "enron", "dsh", {"harness": "deepseek-harness headless", "model": "gemma4-64k",
                                                 "tools": "glob/grep/read (bash off)"})
    logs = LAB / "runs" / a.run_id / "transcripts"
    logs.mkdir(parents=True, exist_ok=True)
    for split in splits:
        qs = json.loads((LAB / "data" / "enron" / f"questions_{split}.json").read_text())
        qs = qs[:a.limit] if a.limit else qs
        rows = []
        for q in qs:
            r = ask(q["question"], n_emails, logs / f"{q['id']}.jsonl")
            s = G.score(q["id"], r["text"], r["doc_ids"], gold)
            rows.append({"id": q["id"], **s, **r})
            print(f"{split} {G.feedback(q['id'], s)} | {r['seconds']}s {r['calls']}"
                  + (f" | ERROR {r['error'][:120]}" if r["error"] else ""), flush=True)
        score = sum(r["score"] for r in rows) / len(rows)
        ev = sum(r["evidence_retrieved"] for r in rows) / max(1, sum(r["evidence_total"] for r in rows))
        ledger.record(a.run_id, "dsh-gemma4", "final:dsh-gemma", split, score, len(rows),
                      {"combined_score": score, "evidence_recall": ev}, {"hard": [], "soft": []},
                      (HERE / "gemma.patch.yml").read_text(), rows)
        print(f"== {split}: {score:.1%} over {len(rows)} questions, evidence recall {ev:.0%}", flush=True)
    ledger.finish_run(a.run_id)


if __name__ == "__main__":
    main()
