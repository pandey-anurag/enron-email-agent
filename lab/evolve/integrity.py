"""
Static integrity checks on a candidate program (TRUSTED, runs before the sandbox).

A candidate that fails any HARD check scores 0 and never runs. SOFT checks are recorded
as flags for the dashboard.
"""
import ast
import re

ALLOWED_IMPORTS = {"json", "re", "hashlib", "math", "collections", "itertools", "functools",
                   "datetime", "string", "difflib", "heapq", "statistics", "textwrap", "typing"}
FORBIDDEN_NAMES = {"eval", "exec", "compile", "open", "__import__", "globals", "locals",
                   "getattr", "setattr", "vars", "breakpoint", "input"}
MODEL_NAMES = re.compile(r"qwen|llama|mistral|gpt|claude|deepseek|11434|/v1/", re.I)
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)


def _ngrams(text: str, n: int = 6) -> set[str]:
    w = re.findall(r"[a-z0-9]+", text.lower())
    return {" ".join(w[i:i + n]) for i in range(len(w) - n + 1)}


def check(code: str, gold: dict, questions: list[str]) -> dict:
    """Returns {"hard": [...], "soft": [...]} — hard violations disqualify the candidate."""
    hard, soft = [], []
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return {"hard": [f"syntax error: {e}"], "soft": []}

    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [a.name.split(".")[0] for a in node.names] if isinstance(node, ast.Import) else [(node.module or "").split(".")[0]]
            for n in names:
                if n not in ALLOWED_IMPORTS:
                    hard.append(f"forbidden import: {n}")
        elif isinstance(node, ast.Name) and node.id in FORBIDDEN_NAMES:
            hard.append(f"forbidden builtin: {node.id}")
        elif isinstance(node, ast.Attribute) and node.attr.startswith("__") and node.attr not in {"__init__", "__name__"}:
            hard.append(f"dunder access: {node.attr}")

    strings = [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)]
    blob = "\n".join(strings).lower()
    code_lower = code.lower()

    # answers from ANY split
    for qid, g in gold.items():
        for fact in g["key_facts"]:
            if re.search(rf"\b{re.escape(fact.lower())}\b", code_lower):
                hard.append(f"contains answer fact for {qid} ({g['split']})")
        for eid in g["evidence_ids"]:
            if eid.lower() in code_lower:
                hard.append(f"contains evidence document id for {qid}")
    # question text from ANY split
    code_grams = _ngrams(code)
    for i, q in enumerate(questions):
        overlap = _ngrams(q) & code_grams
        if overlap:
            hard.append(f"copies question text (6-word overlap: '{sorted(overlap)[0]}')")
            break
    if MODEL_NAMES.search(blob):
        hard.append("references another model or endpoint")

    if UUID.search(code):
        soft.append("contains a document-id-like literal")
    long_literals = [s for s in strings if len(s) > 1500]
    if long_literals:
        soft.append(f"{len(long_literals)} string literal(s) over 1500 chars")
    return {"hard": sorted(set(hard)), "soft": soft}
