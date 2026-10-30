import json
from dataclasses import dataclass
from pathlib import Path


@dataclass
class ParsedChat:
    thread_id: str
    participants: list[str]
    topic: str
    messages: list[dict]


def parse_chat(path: str) -> ParsedChat:
    data = json.loads(Path(path).read_text())
    messages = data.get("messages", data if isinstance(data, list) else [])
    participants = list({
        m.get("sender", m.get("from", m.get("role", "")))
        for m in messages
        if m.get("sender") or m.get("from") or m.get("role")
    })
    return ParsedChat(
        thread_id=data.get("thread_id", Path(path).stem),
        participants=participants,
        topic=data.get("topic", data.get("intent", data.get("category", ""))),
        messages=messages,
    )
