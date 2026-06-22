import ast
from pathlib import Path


def test_mcp_server_imports():
    import mcp
    from mcp.server import Server
    from mcp import types
    assert True


def test_mcp_server_defines_all_tools():
    src = Path("mcp_server/server.py").read_text()
    tree = ast.parse(src)
    func_names = {node.name for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)}
    expected = {
        "list_files", "read_file", "search_files",
        "list_emails", "read_email", "search_emails",
        "list_chats", "read_chat",
        "query_orders", "query_shipments", "query_bills",
    }
    assert expected.issubset(func_names), f"Missing tools: {expected - func_names}"
