"""
HERB (Salesforce, 2025, CC-BY-NC, synthetic): enterprise "deep search" over the artifacts of
software products — Slack threads, meeting transcripts and chats, documents, links and pull
requests — plus employee and customer directories. Questions are multi-hop, and some are
unanswerable (the right answer is that the artifacts don't say).

We take PRODUCTS products; the corpus is all their artifacts + both directories. Per product ~12
answerable questions (mixed types, at most MAX_CITES cited artifacts) and ~4 unanswerable.
List answers (employee ids, companies, PR links) are scored as key facts; free-text ('content')
and unanswerable questions are judge-scored.

    lab/.venv/bin/python -m lab.evalsets.herb
"""
import collections
import json
import random

from lab.evalsets import common

RAW = common.DATA / "raw" / "herb"
PRODUCTS = 3
ANSWERABLE, UNANSWERABLE = 12, 4
MAX_CITES = 60
SEED = 7


def _slack(m: dict) -> tuple[str, list[str]]:
    msg = m["Message"]
    lines = [f"[{m['Channel']['name']}] {msg['User']['timestamp']} {msg['User']['userId']}: {msg['User']['text']}"]
    ids = [m["id"], msg["User"].get("utterranceID")]
    for r in m.get("ThreadReplies") or []:
        u = r.get("User", r)
        lines.append(f"  reply {u.get('timestamp', '')} {u.get('userId', '')}: {u.get('text', '')}")
        ids.append(r.get("utterranceID") or u.get("utterranceID"))
    return "\n".join(lines), [i for i in ids if i]


def _artifacts(product: str, p: dict) -> tuple[list[dict], dict[str, str]]:
    """Corpus docs for one product, and a map from every citable id to the doc that holds it."""
    docs, owner = [], {}

    def add(id_: str, kind: str, title: str, text: str, extra_ids=(), **meta):
        doc_id = f"{product}/{id_}"
        docs.append({"id": doc_id, "title": title, "text": text, "meta": {"type": kind, "product": product, **meta}})
        for i in (id_, *extra_ids):
            owner.setdefault(i, doc_id)

    for m in p.get("slack", []):
        text, ids = _slack(m)
        add(m["id"], "slack", f"#{m['Channel']['name']} message", text, ids, date=m["Message"]["User"]["timestamp"])
    for d in p.get("documents", []):
        add(d["id"], "document", f"{d.get('type', 'document')} by {d.get('author', '')}", d["content"],
            author=d.get("author", ""), date=d.get("date", ""), link=d.get("document_link", ""))
    for t in p.get("meeting_transcripts", []):
        add(t["id"], "meeting_transcript", f"{t.get('document_type', 'meeting')} {t.get('date', '')}",
            f"Participants: {', '.join(t.get('participants', []))}\n{t['transcript']}", date=t.get("date", ""))
    for c in p.get("meeting_chats", []):
        add(c["id"], "meeting_chat", f"meeting chat {c.get('date', '')}", json.dumps({k: v for k, v in c.items() if k != "id"}),
            date=c.get("date", ""))
    for u in p.get("urls", []):
        add(u["id"], "url", u["link"], f"{u['link']}\n{u.get('description', '')}")
    for pr in p.get("prs", []):
        reviews = "\n".join(f"  review {r['user']['login']} {r['state']} {r.get('submitted_at', '')}: {r.get('comment', '')}"
                            for r in pr.get("reviews", []))
        add(pr["id"], "pull_request", pr["title"],
            f"{pr['title']}\n{pr['link']}\nauthor {pr['user']['login']} created {pr['created_at']} state {pr['state']} "
            f"merged {pr['merged']}\n{pr['summary']}\n{reviews}", author=pr["user"]["login"], date=pr["created_at"])
    return docs, owner


def build() -> None:
    rng = random.Random(SEED)
    files = sorted((RAW / "products").glob("*.json"))
    docs = [{"id": f"employee/{e['employee_id']}", "title": f"Employee {e['employee_id']}",
             "text": f"Employee {e['employee_id']}: {e['name']}, {e['role']}, {e['location']}, org {e['org']}",
             "meta": {"type": "directory"}}
            for e in json.loads((RAW / "metadata" / "employee.json").read_text()).values()]
    docs += [{"id": f"customer/{c['id']}", "title": f"Customer {c['id']}",
              "text": f"Customer {c['id']}: {c['name']}, {c['role']} at {c['company']}", "meta": {"type": "directory"}}
             for c in json.loads((RAW / "metadata" / "customers_data.json").read_text())]
    items, dropped = [], 0
    for f in sorted(rng.sample(files, PRODUCTS)):
        product, p = f.stem, json.loads(f.read_text())
        pdocs, owner = _artifacts(product, p)
        docs += pdocs
        by_type = collections.defaultdict(list)
        for i, q in enumerate(p["answerable_questions"]):
            if len(q["citations"]) <= MAX_CITES:
                by_type[q["type"]].append((i, q))
        picked = []
        while len(picked) < ANSWERABLE and any(by_type.values()):  # round-robin over answer types
            for t in sorted(by_type):
                if by_type[t] and len(picked) < ANSWERABLE:
                    picked.append(by_type[t].pop(rng.randrange(len(by_type[t]))))
        for i, q in picked:
            groups = sorted({owner[c] for c in q["citations"] if c in owner})
            dropped += len([c for c in q["citations"] if c not in owner])
            gt = q["ground_truth"] if isinstance(q["ground_truth"], list) else [q["ground_truth"]]
            facts = q["type"] != "content"
            items.append({"id": f"{product}-a{i}", "question": q["question"], "metric": "facts" if facts else "judge",
                          "key_facts": [str(x) for x in gt] if facts else [], "reference_answer": "\n".join(map(str, gt)),
                          "answerable": True, "evidence_groups": [[g] for g in groups],
                          "meta": {"product": product, "answer_type": q["type"]}})
        main_docs = [d["id"] for d in sorted((d for d in pdocs if d["meta"]["type"] == "document"),
                                             key=lambda d: -len(d["text"]))[:3]]
        for i in sorted(rng.sample(range(len(p["unanswerable_questions"])), UNANSWERABLE)):
            q = p["unanswerable_questions"][i]
            items.append({"id": f"{product}-u{i}", "question": q if isinstance(q, str) else q["question"], "metric": "judge",
                          "reference_answer": "The artifacts do not contain this information.", "answerable": False,
                          "evidence_groups": [], "control_ids": main_docs,  # control context: the product's main docs
                          "meta": {"product": product, "answer_type": "unanswerable"}})
    print(f"citations without a matching artifact (dropped): {dropped}")
    common.write("herb", docs, items)


if __name__ == "__main__":
    build()
