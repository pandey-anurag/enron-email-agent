"""
Evaluate a harness program on one or all evalsets (ledger + LangSmith, via lab.evalsets.run).

    caffeinate -i lab/.venv/bin/python -m lab.harness.evaluate lab/harness/v0.py [--evalset NAME|all] [--name v0]

Runs the program in-process, so use it for hand-written harness versions; evolved code goes through
the sandboxed lab/harness/run.py. The program sees only the question and the toolbox.
"""
import argparse
import hashlib
from pathlib import Path

from lab.evalsets import common
from lab.evalsets.run import run
from lab.harness.run import load_program
from lab.harness.tools import Tools, build_index


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("program")
    ap.add_argument("--evalset", default="all")
    ap.add_argument("--name", help="contender name in ledger/LangSmith (default: program file stem)")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--no-langsmith", action="store_true")
    a = ap.parse_args()
    program = load_program(a.program)
    code = Path(a.program).read_text()
    name = a.name or Path(a.program).stem
    summary = {}
    for evalset in (common.evalsets() if a.evalset == "all" else [a.evalset]):
        build_index(evalset)
        tools = Tools(evalset)

        def answer(_name, _qid, question, tools=tools):
            t = tools.fork()
            res = program.answer(question, t)
            used = [i for i in res.get("doc_ids", []) if i in t.seen]  # what it used, and a tool really returned
            return {"text": str(res.get("text", "")), "doc_ids": used, "calls": {c: t.calls.count(c) for c in set(t.calls)},
                    "llm_calls": t.llm_calls}

        summary[evalset] = run(evalset, name, answer, {"program": a.program, "code_md5": hashlib.md5(code.encode()).hexdigest()},
                               limit=a.limit, langsmith=not a.no_langsmith)
    print("\n" + "\n".join(f"{n:12} train {r['train']['score']:6.1%}  held-out {r['heldout']['score']:6.1%}  "
                           f"evidence {r['train']['evidence_recall'] or 0:4.0%}" for n, r in summary.items()))


if __name__ == "__main__":
    main()
