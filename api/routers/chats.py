import json

from fastapi import APIRouter, HTTPException

from api.parsers.chat import parse_chat
from db.database import get_connection

router = APIRouter()


def _loads_json_array(value: str | None) -> list:
    try:
        parsed = json.loads(value or "[]")
    except json.JSONDecodeError:
        return []
    return parsed if isinstance(parsed, list) else []


@router.get("")
def list_chats(page: int = 1, limit: int = 50):
    conn = get_connection()
    rows = conn.execute(
        "SELECT id,participants,topic,message_count,start_date FROM chat_threads LIMIT ? OFFSET ?",
        (limit, (page - 1) * limit),
    ).fetchall()
    conn.close()
    chats = []
    for row in rows:
        item = dict(row)
        item["participants"] = _loads_json_array(item.get("participants"))
        chats.append(item)
    return chats


@router.get("/{chat_id}")
def read_chat(chat_id: str):
    conn = get_connection()
    row = conn.execute(
        "SELECT ct.*, f.path FROM chat_threads ct JOIN files f ON ct.file_id = f.id WHERE ct.id = ?",
        (chat_id,),
    ).fetchone()
    conn.close()
    if not row:
        raise HTTPException(404, "Chat not found")
    try:
        parsed = parse_chat(row["path"])
        messages = parsed.messages
    except Exception:
        messages = []
    return {
        "id": row["id"],
        "topic": row["topic"],
        "participants": _loads_json_array(row["participants"]),
        "message_count": row["message_count"],
        "messages": messages,
    }
