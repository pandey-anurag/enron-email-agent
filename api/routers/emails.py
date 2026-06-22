import json

from fastapi import APIRouter, HTTPException, Query

from api.parsers.email_parser import parse_email
from db.database import get_connection

router = APIRouter()


def _loads_json_array(value: str | None) -> list:
    try:
        parsed = json.loads(value or "[]")
    except json.JSONDecodeError:
        return []
    return parsed if isinstance(parsed, list) else []


@router.get("")
def list_emails(page: int = 1, limit: int = 50):
    conn = get_connection()
    rows = conn.execute(
        "SELECT id,sender,recipients,subject,date,thread_id,referenced_order_ids "
        "FROM email_index LIMIT ? OFFSET ?",
        (limit, (page - 1) * limit),
    ).fetchall()
    conn.close()
    emails = []
    for row in rows:
        item = dict(row)
        item["recipients"] = _loads_json_array(item.get("recipients"))
        item["referenced_order_ids"] = _loads_json_array(item.get("referenced_order_ids"))
        emails.append(item)
    return emails


@router.get("/search")
def search_emails(q: str = Query(..., min_length=1)):
    conn = get_connection()
    rows = conn.execute(
        "SELECT ei.id,ei.sender,ei.subject,ei.date FROM email_index ei "
        "JOIN files f ON ei.file_id = f.id "
        "WHERE ei.subject LIKE ? OR ei.sender LIKE ? OR f.parsed_text LIKE ?",
        (f"%{q}%", f"%{q}%", f"%{q}%"),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


@router.get("/{email_id}")
def read_email(email_id: str):
    conn = get_connection()
    row = conn.execute(
        "SELECT ei.*, f.path FROM email_index ei JOIN files f ON ei.file_id = f.id WHERE ei.id = ?",
        (email_id,),
    ).fetchone()
    conn.close()
    if not row:
        raise HTTPException(404, "Email not found")
    try:
        parsed = parse_email(row["path"])
        body = parsed.body
    except Exception:
        body = ""
    return {
        "id": row["id"],
        "sender": row["sender"],
        "recipients": json.loads(row["recipients"] or "[]"),
        "subject": row["subject"],
        "date": row["date"],
        "thread_id": row["thread_id"],
        "body": body,
        "referenced_order_ids": _loads_json_array(row["referenced_order_ids"]),
        "referenced_file_ids": _loads_json_array(row["referenced_file_ids"]),
    }
