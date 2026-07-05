"""
Graph inspector — prints structure stats and generates an interactive HTML
visualization for a focal node's neighbourhood.

Usage:
    # Stats only
    PYTHONPATH=. .venv/bin/python3.11 db/inspect_graph.py

    # Subgraph centred on a specific person
    PYTHONPATH=. .venv/bin/python3.11 db/inspect_graph.py --focus vince.kaminski@enron.com

    # Subgraph centred on a specific email (by id)
    PYTHONPATH=. .venv/bin/python3.11 db/inspect_graph.py --focus <email-id>

    # Wider neighbourhood (default depth=1)
    PYTHONPATH=. .venv/bin/python3.11 db/inspect_graph.py --focus raislerk@sullcrom.com --depth 2
"""
import argparse
import json
import webbrowser
from collections import Counter
from pathlib import Path

import networkx as nx
from pyvis.network import Network

GRAPH_DIR = Path(__file__).parent.parent / "graph"
OUT_PATH = Path(__file__).parent.parent / "graph" / "inspect.html"


def load_graph() -> nx.DiGraph:
    with open(GRAPH_DIR / "graph.json") as f:
        return nx.node_link_graph(json.load(f), edges="edges")


def print_stats(G: nx.DiGraph) -> None:
    node_types = Counter(d.get("node_type", "?") for _, d in G.nodes(data=True))
    edge_types = Counter(d.get("edge_type", "?") for _, _, d in G.edges(data=True))

    print("\n═══ Graph stats ══════════════════════════════════")
    print(f"  Total nodes : {G.number_of_nodes():,}")
    for t, n in sorted(node_types.items()):
        print(f"    {t:12s}: {n:,}")
    print(f"  Total edges : {G.number_of_edges():,}")
    for t, n in sorted(edge_types.items()):
        print(f"    {t:12s}: {n:,}")

    # Sample a few persons
    persons = [n for n, d in G.nodes(data=True) if d.get("node_type") == "person"]
    print(f"\n  Sample persons:")
    for p in persons[:5]:
        sent     = sum(1 for _, _, d in G.out_edges(p, data=True) if d.get("edge_type") == "SENT")
        received = sum(1 for _, _, d in G.out_edges(p, data=True) if d.get("edge_type") == "RECEIVED")
        print(f"    {p}  →  sent={sent}  received={received}")

    # Sample a few emails
    emails = [n for n, d in G.nodes(data=True) if d.get("node_type") == "email"]
    print(f"\n  Sample emails:")
    for e in emails[:3]:
        d = G.nodes[e]
        thread_siblings = sum(1 for _, _, ed in G.out_edges(e, data=True) if ed.get("edge_type") == "IN_THREAD")
        print(f"    [{d.get('date','')}] {d.get('from_addr','')} | {d.get('subject','')[:50]}")
        print(f"      thread_siblings={thread_siblings}")
    print()


def build_subgraph(G: nx.DiGraph, focal: str, depth: int) -> nx.DiGraph:
    """Return the ego-graph of `focal` up to `depth` hops (undirected BFS)."""
    if focal not in G:
        # Try case-insensitive match
        matches = [n for n in G.nodes if isinstance(n, str) and n.lower() == focal.lower()]
        if not matches:
            raise ValueError(f"Node '{focal}' not found in graph. Check the id or email address.")
        focal = matches[0]

    nodes = {focal}
    frontier = {focal}
    for _ in range(depth):
        next_frontier = set()
        for n in frontier:
            next_frontier.update(G.successors(n))
            next_frontier.update(G.predecessors(n))
        next_frontier -= nodes
        nodes |= next_frontier
        frontier = next_frontier

    return G.subgraph(nodes).copy(), focal


def render_html(sub: nx.DiGraph, focal: str, out: Path) -> None:
    net = Network(height="800px", width="100%", directed=True, notebook=False)
    net.set_options("""
    {
      "physics": {
        "enabled": true,
        "solver": "forceAtlas2Based",
        "forceAtlas2Based": {"gravitationalConstant": -80, "springLength": 120},
        "stabilization": {"enabled": true, "iterations": 200, "updateInterval": 50}
      },
      "edges": {"arrows": {"to": {"enabled": true, "scaleFactor": 0.5}}, "smooth": false},
      "interaction": {"hover": true, "tooltipDelay": 100}
    }
    """)

    COLORS = {
        "person": "#4A90D9",   # blue
        "email":  "#E67E22",   # orange
    }
    FOCAL_COLOR = "#E74C3C"   # red

    for node_id, data in sub.nodes(data=True):
        ntype = data.get("node_type", "?")
        color = FOCAL_COLOR if node_id == focal else COLORS.get(ntype, "#aaa")

        if ntype == "person":
            label = data.get("email_addr", node_id)
            title = f"Person: {label}"
            size  = 20
        else:
            subj  = (data.get("subject") or "")[:40]
            frm   = data.get("from_addr", "")
            date  = data.get("date", "")[:16]
            label = subj or node_id[:16]
            title = f"{date}  {frm}\n{subj}\n\n{(data.get('body') or '')[:200]}"
            size  = 12

        net.add_node(str(node_id), label=label, title=title, color=color, size=size)

    EDGE_COLORS = {
        "SENT":      "#2ECC71",
        "RECEIVED":  "#95A5A6",
        "IN_THREAD": "#9B59B6",
    }

    for src, dst, data in sub.edges(data=True):
        etype = data.get("edge_type", "")
        net.add_edge(str(src), str(dst),
                     title=etype,
                     color=EDGE_COLORS.get(etype, "#ccc"),
                     width=2 if etype == "SENT" else 1)

    net.write_html(str(out))

    # Inject a listener that disables physics once the layout has stabilized,
    # so nodes stop moving after the initial settle.
    freeze_js = """
    <script>
    document.addEventListener("DOMContentLoaded", function() {
      network.once("stabilizationIterationsDone", function() {
        network.setOptions({ physics: { enabled: false } });
      });
    });
    </script>
    """
    html = out.read_text()
    out.write_text(html.replace("</body>", freeze_js + "</body>"))

    print(f"  Subgraph: {sub.number_of_nodes()} nodes, {sub.number_of_edges()} edges")
    print(f"  Written: {out}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--focus", default=None,
                        help="Email address or node id to centre the subgraph on")
    parser.add_argument("--depth", type=int, default=1,
                        help="Hop depth around the focal node (default 1)")
    args = parser.parse_args()

    print("Loading graph...")
    G = load_graph()
    print_stats(G)

    if args.focus:
        print(f"\nBuilding subgraph for: {args.focus}  (depth={args.depth})")
        sub, focal = build_subgraph(G, args.focus, args.depth)
        render_html(sub, focal, OUT_PATH)
        webbrowser.open(f"file://{OUT_PATH.resolve()}")
    else:
        print("Pass --focus <email_or_id> to generate an interactive subgraph.")


if __name__ == "__main__":
    main()
