from pathlib import Path

from fastapi import APIRouter, HTTPException, Query

from api import parsers
from db.database import get_connection

router = APIRouter()


def _get_parsed_text(row) -> str:
    if row["parsed_text"]:
        return row["parsed_text"]
    ft = row["type"]
    path = row["path"]
    try:
        match ft:
            case "pdf":
                text = parsers.pdf.parse_pdf(path)
            case "xlsx" | "xls":
                text = parsers.excel.parse_excel(path)
            case "csv":
                text = Path(path).read_text(errors="replace")[:50_000]
            case "eml":
                e = parsers.email_parser.parse_email(path)
                text = f"Subject: {e.subject}\nFrom: {e.sender}\n\n{e.body}"
            case "json":
                c = parsers.chat.parse_chat(path)
                text = "\n".join(
                    m.get("text", m.get("utterance", m.get("content", "")))
                    for m in c.messages
                )
            case "pptx":
                text = parsers.pptx_parser.parse_pptx(path)
            case _:
                text = Path(path).read_text(errors="replace")
    except Exception:
        text = ""
    conn = get_connection()
    conn.execute("UPDATE files SET parsed_text = ? WHERE id = ?", (text, row["id"]))
    conn.commit()
    conn.close()
    return text


@router.get("")
def list_files(page: int = 1, limit: int = 50, type: str = None):
    conn = get_connection()
    if type:
        rows = conn.execute(
            "SELECT id,name,type,path,date,size_bytes FROM files WHERE type=? LIMIT ? OFFSET ?",
            (type, limit, (page - 1) * limit),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT id,name,type,path,date,size_bytes FROM files LIMIT ? OFFSET ?",
            (limit, (page - 1) * limit),
        ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


@router.get("/search")
def search_files(q: str = Query(..., min_length=1)):
    conn = get_connection()
    rows = conn.execute(
        "SELECT id,name,type,path,date FROM files WHERE parsed_text LIKE ? OR name LIKE ?",
        (f"%{q}%", f"%{q}%"),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


@router.get("/{file_id}")
def read_file(file_id: str):
    conn = get_connection()
    row = conn.execute("SELECT * FROM files WHERE id = ?", (file_id,)).fetchone()
    conn.close()
    if not row:
        raise HTTPException(404, "File not found")
    return {"id": row["id"], "name": row["name"], "type": row["type"],
            "content": _get_parsed_text(row)}
