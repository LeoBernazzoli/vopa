#!/usr/bin/env python3
"""Render a self-contained HTML knowledge-graph viewer from extraction JSON."""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import math
from pathlib import Path

import networkx as nx

TYPE_COLORS = {
    "concept": "#1f77b4",
    "procedure": "#ff7f0e",
    "term": "#2ca02c",
    "role": "#d62728",
    "tool": "#9467bd",
    "policy": "#8c564b",
    "metric": "#e377c2",
    "reference": "#17becf",
}


def _safe_id(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _pick_entity_id(entity: dict) -> str:
    entity_id = str(entity.get("entity_id") or "").strip()
    if entity_id:
        return entity_id
    name = str(entity.get("name") or "").strip()
    if name:
        return _safe_id(name.lower())
    return _safe_id(json.dumps(entity, sort_keys=True, ensure_ascii=False))


def _build_graph_data(data: dict, max_nodes: int) -> tuple[list[dict], list[dict], dict]:
    entities = list(data.get("entities") or [])
    relations = list(data.get("relations") or [])

    # Keep top entities by vote/confidence when max_nodes is requested.
    entities_sorted = sorted(
        entities,
        key=lambda e: (
            float(e.get("vote_count", 0) or 0),
            float(e.get("confidence", 0.0) or 0.0),
        ),
        reverse=True,
    )
    if max_nodes > 0:
        entities_sorted = entities_sorted[:max_nodes]

    node_by_id: dict[str, dict] = {}
    name_to_id: dict[str, str] = {}
    for ent in entities_sorted:
        node_id = _pick_entity_id(ent)
        name = str(ent.get("name") or "").strip()
        ent_type = str(ent.get("type") or "concept").strip().lower()
        vote_count = int(ent.get("vote_count", 0) or 0)
        confidence = float(ent.get("confidence", 0.0) or 0.0)
        node_by_id[node_id] = {
            "id": node_id,
            "label": name[:64] if name else node_id[:8],
            "fullLabel": name or node_id,
            "type": ent_type,
            "votes": vote_count,
            "confidence": confidence,
            "definition": str(ent.get("definition") or "").strip(),
            "color": TYPE_COLORS.get(ent_type, "#5f6c80"),
            "size": max(4.5, min(13.0, 4.5 + math.log1p(max(vote_count, 0)) * 2.3)),
        }
        if name:
            name_to_id[name.strip().lower()] = node_id

    edges: list[dict] = []
    edge_keys = set()
    for rel in relations:
        src = str(rel.get("source_entity_id") or "").strip()
        dst = str(rel.get("target_entity_id") or "").strip()
        if not src:
            src_name = str(rel.get("source_name") or "").strip().lower()
            src = name_to_id.get(src_name, "")
        if not dst:
            dst_name = str(rel.get("target_name") or "").strip().lower()
            dst = name_to_id.get(dst_name, "")
        if not src or not dst or src == dst:
            continue
        if src not in node_by_id or dst not in node_by_id:
            continue
        rel_type = str(rel.get("relation_type") or "related_to").strip().lower()
        confidence = float(rel.get("confidence", 0.0) or 0.0)
        key = (src, dst, rel_type)
        if key in edge_keys:
            continue
        edge_keys.add(key)
        edges.append(
            {
                "id": _safe_id("|".join(key)),
                "source": src,
                "target": dst,
                "type": rel_type,
                "confidence": confidence,
                "evidence": str(rel.get("evidence_text") or "").strip(),
            }
        )

    g = nx.DiGraph()
    for node_id in node_by_id:
        g.add_node(node_id)
    for edge in edges:
        g.add_edge(edge["source"], edge["target"])

    # Deterministic layout for reproducibility.
    if g.number_of_nodes() > 0:
        k = 2.2 / math.sqrt(max(1, g.number_of_nodes()))
        pos = nx.spring_layout(g, seed=42, k=k, iterations=140)
    else:
        pos = {}

    for node_id, node in node_by_id.items():
        x, y = pos.get(node_id, (0.0, 0.0))
        node["x"] = float(x) * 1200.0
        node["y"] = float(y) * 900.0

    nodes = list(node_by_id.values())
    meta = {
        "total_entities_in_file": len(entities),
        "total_relations_in_file": len(relations),
        "nodes_rendered": len(nodes),
        "edges_rendered": len(edges),
        "doc_type": str((data.get("classification") or {}).get("document_type") or "unknown"),
        "domain": str((data.get("classification") or {}).get("domain") or "unknown"),
        "sub_domain": str((data.get("classification") or {}).get("sub_domain") or "unknown"),
    }
    return nodes, edges, meta


def _render_html(nodes: list[dict], edges: list[dict], meta: dict, source_name: str) -> str:
    nodes_json = json.dumps(nodes, ensure_ascii=False)
    edges_json = json.dumps(edges, ensure_ascii=False)
    meta_json = json.dumps(meta, ensure_ascii=False)
    title = html.escape(source_name)
    return f"""<!doctype html>
<html lang="it">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>V15.2 Graph Viewer</title>
  <style>
    :root {{
      --bg: #f3f6fb;
      --panel: #ffffff;
      --line: #d4deed;
      --ink: #1c2a3a;
      --muted: #617086;
      --accent: #145efb;
    }}
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; background: var(--bg); color: var(--ink); font: 14px/1.35 -apple-system, BlinkMacSystemFont, Segoe UI, Arial, sans-serif; }}
    .wrap {{ display: grid; grid-template-columns: 340px 1fr; min-height: 100vh; }}
    .left {{ border-right: 1px solid var(--line); background: var(--panel); padding: 14px; overflow: auto; }}
    .right {{ position: relative; min-height: 100vh; }}
    h1 {{ margin: 0 0 8px; font-size: 20px; }}
    .muted {{ color: var(--muted); font-size: 12px; }}
    .kpi {{ margin-top: 10px; display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }}
    .card {{ border: 1px solid var(--line); border-radius: 10px; padding: 8px; background: #f9fbff; }}
    .card b {{ display: block; font-size: 18px; }}
    label {{ display: block; margin-top: 12px; font-weight: 600; }}
    input, select {{
      width: 100%;
      margin-top: 5px;
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 8px;
      background: #fff;
    }}
    button {{
      margin-top: 9px;
      width: 100%;
      border: 0;
      border-radius: 8px;
      padding: 9px;
      background: var(--accent);
      color: #fff;
      font-weight: 600;
      cursor: pointer;
    }}
    button.secondary {{ background: #e8efff; color: #243857; }}
    .legend {{ margin-top: 12px; font-size: 12px; color: var(--muted); }}
    #stage {{
      width: 100%;
      height: 100vh;
      display: block;
      background:
        radial-gradient(circle at 20% 20%, #ffffff 0, #f7f9ff 45%, #eef3ff 100%);
      cursor: grab;
    }}
    #stage:active {{ cursor: grabbing; }}
    .tooltip {{
      position: absolute;
      pointer-events: none;
      background: rgba(17, 24, 39, 0.94);
      color: #fff;
      max-width: 360px;
      border-radius: 8px;
      padding: 8px 10px;
      font-size: 12px;
      line-height: 1.35;
      display: none;
      z-index: 4;
      box-shadow: 0 10px 35px rgba(0, 0, 0, 0.22);
    }}
  </style>
</head>
<body>
  <div class="wrap">
    <aside class="left">
      <h1>Knowledge Graph</h1>
      <div class="muted" id="ctx"></div>
      <div class="kpi">
        <div class="card"><b id="nodeCount">0</b>Nodi</div>
        <div class="card"><b id="edgeCount">0</b>Archi</div>
      </div>

      <label for="search">Cerca entita</label>
      <input id="search" placeholder="es. Dante, stilnovismo..." />
      <button id="findBtn">Trova e centra</button>

      <label for="relType">Filtra relazione</label>
      <select id="relType"></select>
      <button id="applyFilter" class="secondary">Applica filtro</button>
      <button id="reset" class="secondary">Reset vista</button>

      <div class="legend">
        Pan: drag sfondo<br />
        Zoom: rotella mouse<br />
        Hover nodo/arco: dettagli<br /><br />
        Source: <code>{title}</code>
      </div>
    </aside>
    <main class="right">
      <svg id="stage" viewBox="-1500 -1100 3000 2200">
        <defs>
          <marker id="arrow" markerWidth="8" markerHeight="8" refX="7" refY="3.5" orient="auto">
            <polygon points="0 0, 8 3.5, 0 7" fill="#5f6c80"></polygon>
          </marker>
        </defs>
        <g id="viewport">
          <g id="edges"></g>
          <g id="nodes"></g>
        </g>
      </svg>
      <div id="tooltip" class="tooltip"></div>
    </main>
  </div>
  <script>
    const nodes = {nodes_json};
    const edges = {edges_json};
    const meta = {meta_json};

    const ctx = document.getElementById("ctx");
    const nodeCount = document.getElementById("nodeCount");
    const edgeCount = document.getElementById("edgeCount");
    const relType = document.getElementById("relType");
    const search = document.getElementById("search");
    const tooltip = document.getElementById("tooltip");
    const svg = document.getElementById("stage");
    const viewport = document.getElementById("viewport");
    const gEdges = document.getElementById("edges");
    const gNodes = document.getElementById("nodes");

    ctx.textContent = `${{meta.doc_type}} | ${{meta.domain}} / ${{meta.sub_domain}}`;
    nodeCount.textContent = String(meta.nodes_rendered);
    edgeCount.textContent = String(meta.edges_rendered);

    const edgeTypes = Array.from(new Set(edges.map(e => e.type))).sort();
    relType.innerHTML = ['<option value="">Tutte</option>', ...edgeTypes.map(t => `<option value="${{t}}">${{t}}</option>`)].join("");

    let tx = 0;
    let ty = 0;
    let scale = 1;
    let dragging = false;
    let dragStartX = 0;
    let dragStartY = 0;
    let dragTx = 0;
    let dragTy = 0;

    function applyTransform() {{
      viewport.setAttribute("transform", `translate(${{tx}} ${{ty}}) scale(${{scale}})`);
    }}

    function esc(s) {{
      return String(s || "").replace(/[&<>"]/g, c => ({{"&":"&amp;","<":"&lt;",">":"&gt;","\\"":"&quot;"}}[c]));
    }}

    function showTip(x, y, htmlText) {{
      tooltip.innerHTML = htmlText;
      tooltip.style.display = "block";
      tooltip.style.left = `${{x + 12}}px`;
      tooltip.style.top = `${{y + 12}}px`;
    }}

    function hideTip() {{
      tooltip.style.display = "none";
    }}

    function render(filterType = "") {{
      const activeEdges = filterType ? edges.filter(e => e.type === filterType) : edges;
      edgeCount.textContent = String(activeEdges.length);
      gEdges.innerHTML = "";
      gNodes.innerHTML = "";

      for (const e of activeEdges) {{
        const src = nodes.find(n => n.id === e.source);
        const dst = nodes.find(n => n.id === e.target);
        if (!src || !dst) continue;
        const line = document.createElementNS("http://www.w3.org/2000/svg", "line");
        line.setAttribute("x1", src.x);
        line.setAttribute("y1", src.y);
        line.setAttribute("x2", dst.x);
        line.setAttribute("y2", dst.y);
        line.setAttribute("stroke", "#7b889d");
        line.setAttribute("stroke-width", "1");
        line.setAttribute("stroke-opacity", "0.55");
        line.setAttribute("marker-end", "url(#arrow)");
        line.addEventListener("mousemove", (ev) => showTip(
          ev.clientX, ev.clientY,
          `<b>${{esc(e.type)}}</b><br/>conf: ${{Number(e.confidence || 0).toFixed(2)}}<br/>${{esc(e.evidence || "")}}`
        ));
        line.addEventListener("mouseleave", hideTip);
        gEdges.appendChild(line);
      }}

      for (const n of nodes) {{
        const c = document.createElementNS("http://www.w3.org/2000/svg", "circle");
        c.setAttribute("cx", n.x);
        c.setAttribute("cy", n.y);
        c.setAttribute("r", n.size);
        c.setAttribute("fill", n.color);
        c.setAttribute("fill-opacity", "0.88");
        c.setAttribute("stroke", "#ffffff");
        c.setAttribute("stroke-width", "1.2");
        c.style.cursor = "pointer";
        c.dataset.nodeId = n.id;
        c.addEventListener("mousemove", (ev) => showTip(
          ev.clientX, ev.clientY,
          `<b>${{esc(n.fullLabel)}}</b><br/>type: ${{esc(n.type)}}<br/>votes: ${{n.votes}}<br/>conf: ${{Number(n.confidence || 0).toFixed(2)}}<br/>${{esc(n.definition || "")}}`
        ));
        c.addEventListener("mouseleave", hideTip);
        c.addEventListener("click", () => focusNode(n));
        gNodes.appendChild(c);
      }}
    }}

    function focusNode(n) {{
      tx = -n.x + 150;
      ty = -n.y + 120;
      scale = 1.6;
      applyTransform();
    }}

    document.getElementById("applyFilter").addEventListener("click", () => render(relType.value));
    document.getElementById("reset").addEventListener("click", () => {{
      tx = 0; ty = 0; scale = 1;
      applyTransform();
      relType.value = "";
      search.value = "";
      render("");
    }});
    document.getElementById("findBtn").addEventListener("click", () => {{
      const q = search.value.trim().toLowerCase();
      if (!q) return;
      const hit = nodes.find(n => (n.fullLabel || "").toLowerCase().includes(q));
      if (!hit) {{
        alert("Entita non trovata");
        return;
      }}
      focusNode(hit);
    }});

    svg.addEventListener("mousedown", (ev) => {{
      dragging = true;
      dragStartX = ev.clientX;
      dragStartY = ev.clientY;
      dragTx = tx;
      dragTy = ty;
    }});
    window.addEventListener("mouseup", () => dragging = false);
    window.addEventListener("mousemove", (ev) => {{
      if (!dragging) return;
      tx = dragTx + (ev.clientX - dragStartX) / scale;
      ty = dragTy + (ev.clientY - dragStartY) / scale;
      applyTransform();
    }});
    svg.addEventListener("wheel", (ev) => {{
      ev.preventDefault();
      const factor = ev.deltaY < 0 ? 1.12 : 0.9;
      scale = Math.max(0.25, Math.min(7.0, scale * factor));
      applyTransform();
    }}, {{ passive: false }});

    applyTransform();
    render("");
  </script>
</body>
</html>
"""


def _render_classic_html(nodes: list[dict], edges: list[dict], meta: dict, source_name: str) -> str:
    raw_nodes: list[dict] = []
    for n in nodes:
        definition = (n.get("definition") or "").strip()
        tooltip = (
            f"<b>{html.escape(str(n.get('fullLabel') or ''))}</b><br>"
            f"type: {html.escape(str(n.get('type') or ''))}<br>"
            f"confidence: {float(n.get('confidence', 0.0) or 0.0):.2f}<br>"
            f"votes: {int(n.get('votes', 0) or 0)}<br>"
            f"{html.escape(definition[:320])}"
        )
        raw_nodes.append(
            {
                "id": n.get("id"),
                "label": n.get("label"),
                "fullLabel": n.get("fullLabel"),
                "group": n.get("type", "concept"),
                "title": tooltip,
                "value": max(1, int(n.get("votes", 0) or 0)),
            }
        )

    raw_edges: list[dict] = []
    for e in edges:
        evi = (e.get("evidence") or "").strip()
        tooltip = (
            f"<b>{html.escape(str(e.get('type') or ''))}</b><br>"
            f"confidence: {float(e.get('confidence', 0.0) or 0.0):.2f}<br>"
            f"{html.escape(evi[:260])}"
        )
        raw_edges.append(
            {
                "id": e.get("id"),
                "from": e.get("source"),
                "to": e.get("target"),
                "label": e.get("type"),
                "arrows": "to",
                "title": tooltip,
                "rtype": e.get("type"),
            }
        )

    raw_nodes_json = json.dumps(raw_nodes, ensure_ascii=False)
    raw_edges_json = json.dumps(raw_edges, ensure_ascii=False)
    source_esc = html.escape(source_name)
    doc_line = (
        f"{html.escape(str(meta.get('doc_type', 'unknown')))} | "
        f"{html.escape(str(meta.get('domain', 'unknown')))} / "
        f"{html.escape(str(meta.get('sub_domain', 'unknown')))}"
    )
    return f"""<!doctype html><html lang="it"><head><meta charset="utf-8"/><meta name="viewport" content="width=device-width, initial-scale=1"/><title>VOPA Graph Viewer</title><script src="https://unpkg.com/vis-network/standalone/umd/vis-network.min.js"></script><style>:root{{--bg:#f5f7fb;--panel:#fff;--ink:#142033;--muted:#5e6a7f;--line:#dbe2ef;--accent:#0f6dff;}}*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--ink);font:14px/1.4 ui-sans-serif,-apple-system,Segoe UI,Helvetica,Arial}}.wrap{{display:grid;grid-template-columns:340px 1fr;min-height:100vh}}.left{{border-right:1px solid var(--line);background:var(--panel);padding:16px;overflow:auto}}.right{{position:relative}}h1{{margin:0 0 10px;font-size:18px}}.muted{{color:var(--muted);font-size:12px}}.kpi{{margin:14px 0;display:grid;grid-template-columns:1fr 1fr;gap:8px}}.card{{border:1px solid var(--line);border-radius:10px;padding:8px;background:#fbfcff}}.card b{{font-size:16px;display:block}}label{{display:block;margin-top:12px;font-weight:600}}input,select{{width:100%;margin-top:4px;border:1px solid var(--line);border-radius:8px;padding:8px;background:#fff}}button{{margin-top:10px;width:100%;border:0;border-radius:8px;padding:9px;background:var(--accent);color:#fff;font-weight:600;cursor:pointer}}button.secondary{{background:#e9eef9;color:#23324c}}#network{{position:absolute;inset:0}}.legend{{margin-top:14px;font-size:12px;color:var(--muted)}}.legend code{{background:#eef2fb;padding:2px 5px;border-radius:5px}}</style></head><body><div class="wrap"><aside class="left"><h1>Knowledge Graph</h1><div class="muted">{doc_line}</div><div class="kpi"><div class="card"><b>{len(raw_nodes)}</b>Nodi</div><div class="card"><b>{len(raw_edges)}</b>Archi</div></div><label for="search">Cerca entita</label><input id="search" placeholder="es. Dante, Stilnovo..."/><button id="findBtn">Trova e centra</button><label for="relType">Filtra relazione</label><select id="relType"></select><button id="applyFilter" class="secondary">Applica filtro</button><button id="reset" class="secondary">Reset vista</button><div class="legend">Mouse wheel: zoom<br>Drag: sposta nodi<br>Hover: dettaglio nodo/arco<br><br>File: <code>{source_esc}</code></div></aside><main class="right"><div id="network"></div></main></div><script>const rawNodes={raw_nodes_json};const rawEdges={raw_edges_json};const container=document.getElementById('network');const nodeDS=new vis.DataSet(rawNodes);const edgeDS=new vis.DataSet(rawEdges);const options={{nodes:{{shape:'dot',scaling:{{min:6,max:26}},font:{{size:11,face:'Arial'}}}},edges:{{smooth:{{type:'dynamic'}},width:0.7,font:{{size:9,align:'top'}}}},physics:{{stabilization:true,barnesHut:{{gravitationalConstant:-4000,springLength:130}}}},interaction:{{hover:true,tooltipDelay:120}}}};const network=new vis.Network(container,{{nodes:nodeDS,edges:edgeDS}},options);const relType=document.getElementById('relType');const edgeTypes=Array.from(new Set(rawEdges.map(e=>e.rtype))).sort();relType.innerHTML=['<option value="">Tutte</option>',...edgeTypes.map(t=>`<option value="${{t}}">${{t}}</option>`)].join('');document.getElementById('applyFilter').addEventListener('click',()=>{{const t=relType.value;if(!t){{edgeDS.clear();edgeDS.add(rawEdges);return;}}edgeDS.clear();edgeDS.add(rawEdges.filter(e=>e.rtype===t));}});document.getElementById('reset').addEventListener('click',()=>{{edgeDS.clear();edgeDS.add(rawEdges);network.fit({{animation:true}});network.setSelection({{nodes:[],edges:[]}});document.getElementById('search').value='';relType.value='';}});document.getElementById('findBtn').addEventListener('click',()=>{{const q=document.getElementById('search').value.trim().toLowerCase();if(!q)return;const hit=rawNodes.find(n=>(n.fullLabel||n.label).toLowerCase().includes(q));if(!hit)return alert('Entita non trovata');network.selectNodes([hit.id]);network.focus(hit.id,{{scale:1.4,animation:true}});}});network.once('stabilized',()=>network.fit());</script></body></html>"""


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Render V15.2 extraction JSON to HTML graph viewer."
    )
    parser.add_argument("--input", required=True, help="Path to extraction_*.json")
    parser.add_argument("--output", default="", help="Output HTML path (default: next to input)")
    parser.add_argument(
        "--mode", choices=["offline", "classic"], default="offline", help="Viewer mode"
    )
    parser.add_argument("--max-nodes", type=int, default=1400, help="Max nodes to render (0 = all)")
    args = parser.parse_args()

    input_path = Path(args.input).expanduser().resolve()
    if not input_path.exists():
        raise SystemExit(f"Input not found: {input_path}")
    if args.output:
        output_path = Path(args.output).expanduser().resolve()
    else:
        default_name = (
            "knowledge_graph_view_offline.html"
            if args.mode == "offline"
            else "knowledge_graph_view.html"
        )
        output_path = input_path.with_name(default_name)

    data = json.loads(input_path.read_text(encoding="utf-8"))
    nodes, edges, meta = _build_graph_data(data, max_nodes=args.max_nodes)
    html_text = (
        _render_html(nodes, edges, meta, input_path.name)
        if args.mode == "offline"
        else _render_classic_html(nodes, edges, meta, input_path.name)
    )
    output_path.write_text(html_text, encoding="utf-8")
    print(f"HTML written: {output_path}")
    print(f"Mode: {args.mode} | Rendered nodes: {len(nodes)} | edges: {len(edges)}")


if __name__ == "__main__":
    main()
