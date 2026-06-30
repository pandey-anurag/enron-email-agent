"""MCP server — slim mail server API backed by Enron corpus."""
import httpx
from mcp.server.fastmcp import FastMCP

API_BASE = "http://localhost:8000"
mcp = FastMCP("Enron Mail")


def _get(path: str, params: dict = None) -> dict | list:
    with httpx.Client() as client:
        r = client.get(f"{API_BASE}{path}", params={k: v for k, v in (params or {}).items() if v is not None}, timeout=10.0)
        r.raise_for_status()
        return r.json()


def _patch(path: str, body: dict) -> dict:
    with httpx.Client() as client:
        r = client.patch(f"{API_BASE}{path}", json=body, timeout=10.0)
        r.raise_for_status()
        return r.json()


@mcp.tool()
def list_folders() -> list:
    """List all mail folders with their unread and total message counts."""
    return _get("/mail/folders")


@mcp.tool()
def list_messages(folder_id: str, limit: int = 20, offset: int = 0, unread_only: bool = False) -> list:
    """List message headers in a folder. Does not return body content.
    Use unread_only=True to see only unread messages."""
    return _get(f"/mail/folders/{folder_id}/messages", {
        "limit": limit, "offset": offset, "unread_only": unread_only
    })


@mcp.tool()
def get_message(message_id: str) -> dict:
    """Get the full content of a message including body. Automatically marks it as read."""
    return _get(f"/mail/messages/{message_id}")


@mcp.tool()
def search_messages(query: str, folder_id: str = None) -> list:
    """Search messages by subject, sender address, or body text.
    Optionally scope to a specific folder_id."""
    return _get("/mail/messages/search", {"q": query, "folder_id": folder_id})


@mcp.tool()
def search_messages_semantic(query: str, limit: int = 10) -> list:
    """Search messages by meaning rather than exact keywords — useful when you don't
    know the precise terms used in the email. Returns up to `limit` messages ranked
    by semantic similarity. Combine with get_message to read the full body."""
    return _get("/mail/messages/search/semantic", {"q": query, "limit": limit})


@mcp.tool()
def mark_unread(message_id: str) -> dict:
    """Mark a message as unread."""
    return _patch(f"/mail/messages/{message_id}", {"is_read": False})


@mcp.tool()
def find_entity(query: str, type: str = None, limit: int = 5) -> list:
    """Search the email graph for persons, organizations, or topics matching a concept.
    Uses vector similarity — describe what you're looking for in natural language.
    Optionally filter by type='person', 'org', or 'topic'.
    Returns entity nodes with id, name, and type — use the id with get_entity_emails."""
    return _get("/mail/graph/entities", {"q": query, "type": type, "limit": limit})


@mcp.tool()
def get_entity_emails(entity_id: str, query: str = None, limit: int = 10) -> list:
    """Get all emails linked to a graph entity (person, org, or topic).
    Pass the entity id returned by find_entity.
    Provide query to rank results by semantic similarity instead of date.
    Returns email headers — use get_message to read the full body."""
    return _get(f"/mail/graph/entities/{entity_id}/emails", {"limit": limit, "q": query})


@mcp.tool()
def get_thread(message_id: str) -> list:
    """Get all emails in the same thread as message_id.
    Threads are grouped by normalized subject (Re:/Fwd: prefixes stripped).
    Returns full headers for all thread members sorted oldest-first."""
    return _get(f"/mail/graph/threads/{message_id}")


if __name__ == "__main__":
    mcp.run()
