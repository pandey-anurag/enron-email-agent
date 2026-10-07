"""
Sandbox entry point: run one harness program over a question file and write raw answers.

    python -m lab.harness.run <program.py> <benchmark> <questions.json> <out.json> [--workers 4]

Runs INSIDE the sandbox (lab/bin/eval.sb). It sees question text only — never gold answers.
Scoring happens afterwards, outside the sandbox, in lab/evolve/evaluator.py.
"""
import argparse
import importlib
import importlib.util
import json
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutTimeout

PER_QUESTION_TIMEOUT = 300


def load_program(path: str):
    spec = importlib.util.spec_from_file_location("candidate", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("program")
    p.add_argument("benchmark")
    p.add_argument("questions")
    p.add_argument("out")
    p.add_argument("--workers", type=int, default=4)
    a = p.parse_args()

    tools = importlib.import_module(f"lab.bench.{a.benchmark}.primitives").Tools()
    questions = json.loads(open(a.questions).read())
    try:
        program = load_program(a.program)
    except Exception as e:
        json.dump([{"id": q["id"], "text": "", "error": f"load: {type(e).__name__}: {e}"} for q in questions], open(a.out, "w"))
        return

    def one(q):
        t = tools.fork()
        t0 = time.perf_counter()
        try:
            res = program.answer(q["question"], t)
            text = str(res.get("text", "")) if isinstance(res, dict) else str(res)
            err = None
        except Exception as e:
            text, err = "", f"{type(e).__name__}: {e}"
        return {"id": q["id"], "text": text, "seen_ids": sorted(t.seen), "calls": dict(Counter(t.calls)),
                "llm_calls": t.llm_calls, "seconds": round(time.perf_counter() - t0, 1), "error": err}

    results = []
    with ThreadPoolExecutor(max_workers=a.workers) as ex:
        futs = {q["id"]: ex.submit(one, q) for q in questions}
        for q in questions:
            try:
                results.append(futs[q["id"]].result(timeout=PER_QUESTION_TIMEOUT))
            except FutTimeout:
                results.append({"id": q["id"], "text": "", "seen_ids": [], "calls": {}, "llm_calls": 0,
                                "seconds": PER_QUESTION_TIMEOUT, "error": "timeout"})
    json.dump(results, open(a.out, "w"), indent=1)


if __name__ == "__main__":
    main()
