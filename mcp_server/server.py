"""MCP server — Enron email corpus via FAISS+NetworkX graph."""
import httpx
from mcp.server.fastmcp import FastMCP

API_BASE = "http://localhost:8000"
mcp = FastMCP("Enron Mail")


def _get(path: str, params: dict = None) -> dict | list:
    with httpx.Client() as client:
        r = client.get(
            f"{API_BASE}{path}",
            params={k: v for k, v in (params or {}).items() if v is not None},
            timeout=15.0,
        )
        r.raise_for_status()
        return r.json()


def _patch(path: str, body: dict) -> dict:
    with httpx.Client() as client:
        r = client.patch(f"{API_BASE}{path}", json=body, timeout=10.0)
        r.raise_for_status()
        return r.json()


# ---------------------------------------------------------------------------
# Mail folder / message tools (unchanged)
# ---------------------------------------------------------------------------

@mcp.tool()
def list_folders() -> list:
    """List all mail folders with their unread and total message counts."""
    return _get("/mail/folders")


@mcp.tool()
def list_messages(folder_id: str, limit: int = 20, offset: int = 0, unread_only: bool = False) -> list:
    """List message headers in a folder. Does not return body content.
    Use unread_only=True to see only unread messages."""
    return _get(f"/mail/folders/{folder_id}/messages", {
        "limit": limit, "offset": offset, "unread_only": unread_only,
    })


@mcp.tool()
def get_message(message_id: str) -> dict:
    """Get the full content of a message including body. Automatically marks it as read."""
    return _get(f"/mail/messages/{message_id}")


@mcp.tool()
def search_messages(query: str, folder_id: str = None) -> list:
    """Full-text keyword search over subject, body, and sender address."""
    return _get("/mail/messages/search", {"q": query, "folder_id": folder_id})


@mcp.tool()
def mark_unread(message_id: str) -> dict:
    """Mark a message as unread."""
    return _patch(f"/mail/messages/{message_id}", {"is_read": False})


# ---------------------------------------------------------------------------
# Graph tools — FAISS vector search + NetworkX traversal
# ---------------------------------------------------------------------------

@mcp.tool()
def find_emails(query: str, limit: int = 5) -> list:
    """Semantic search over all email nodes using vector similarity.
    Returns up to `limit` emails ranked by cosine similarity to the query.
    Each result includes id, from_addr, to_addrs, subject, date, body, and score.
    Use the id with get_email_neighbors to traverse the graph."""
    return _get("/graph/search", {"q": query, "limit": limit})


@mcp.tool()
def get_person(person_id: str) -> dict:
    """Look up a person node by email address (e.g. 'vince.kaminski@enron.com').
    Returns the node with id, email_addr, and label."""
    return _get(f"/graph/person/{person_id}")


@mcp.tool()
def get_person_emails(
    person_id: str,
    role: str = "sent",
    query: str = None,
    limit: int = 10,
) -> list:
    """Get emails connected to a person node.
    person_id — email address (e.g. 'vince.kaminski@enron.com')
    role      — 'sent' (authored), 'received', or 'all'
    query     — optional; if provided, results are ranked by semantic similarity
    Returns full email nodes including body."""
    return _get("/graph/person/emails", {"person_id": person_id, "role": role, "q": query, "limit": limit})


@mcp.tool()
def get_email_neighbors(email_id: str, limit: int = 10) -> dict:
    """Return the graph neighborhood of an email node.
    Returns:
      sender       — person node who sent this email
      recipients   — list of person nodes who received it
      thread_emails — other emails in the same thread (by normalised subject)
    Use this to traverse from an email to its participants or thread siblings."""
    return _get(f"/graph/email/{email_id}/neighbors", {"limit": limit})


if __name__ == "__main__":
    mcp.run()
