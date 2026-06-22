"""MCP server — thin wrapper over the FastAPI data layer via httpx."""
import httpx
from mcp.server.fastmcp import FastMCP

API_BASE = "http://localhost:8000"
mcp = FastMCP("FreightFlow Data")


def _get(path: str, params: dict = None) -> dict | list:
    with httpx.Client() as client:
        r = client.get(f"{API_BASE}{path}", params=params or {}, timeout=10.0)
        r.raise_for_status()
        return r.json()


@mcp.tool()
def list_files(type: str = None, page: int = 1) -> list:
    """List all indexed files. Optionally filter by type (pdf, xlsx, eml, json, pptx, csv, txt)."""
    return _get("/files", {"type": type, "page": page})


@mcp.tool()
def read_file(file_id: str) -> dict:
    """Read the full parsed text content of a file by its ID."""
    return _get(f"/files/{file_id}")


@mcp.tool()
def search_files(q: str) -> list:
    """Full-text search across all indexed file content."""
    return _get("/files/search", {"q": q})


@mcp.tool()
def list_emails(page: int = 1) -> list:
    """List all indexed emails with sender, subject, date, and referenced order IDs."""
    return _get("/emails", {"page": page})


@mcp.tool()
def read_email(email_id: str) -> dict:
    """Read the full body of an email by its ID."""
    return _get(f"/emails/{email_id}")


@mcp.tool()
def search_emails(q: str) -> list:
    """Search email subjects and bodies."""
    return _get("/emails/search", {"q": q})


@mcp.tool()
def list_chats(page: int = 1) -> list:
    """List all chat threads with participants, topic, and message count."""
    return _get("/chats", {"page": page})


@mcp.tool()
def read_chat(chat_id: str) -> dict:
    """Read full message transcript of a chat thread."""
    return _get(f"/chats/{chat_id}")


@mcp.tool()
def query_orders(customer: str = None, page: int = 1) -> list:
    """Query ERP orders. Optionally filter by customer ID prefix."""
    return _get("/db/orders", {"customer": customer, "page": page})


@mcp.tool()
def query_shipments(status: str = None, carrier: str = None, page: int = 1) -> list:
    """Query shipment records. Filter by status (e.g. 'Delivered') or carrier name."""
    return _get("/db/shipments", {"status": status, "carrier": carrier, "page": page})


@mcp.tool()
def query_bills(port: str = None, page: int = 1) -> list:
    """Query bills of lading. Optionally filter by port of lading or unlading."""
    return _get("/db/bills-of-lading", {"port": port, "page": page})


if __name__ == "__main__":
    mcp.run()
