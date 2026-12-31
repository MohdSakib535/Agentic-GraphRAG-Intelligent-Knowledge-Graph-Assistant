"""Interactive knowledge-graph visualisation (pyvis / vis.js).

Entity names come from documents (and possibly LLM extraction), so tooltip text is escaped (labels are drawn on a
canvas, not parsed as HTML) and the graph is rendered from a ``data:`` URL iframe, which has an opaque origin and
cannot reach the Streamlit app. Nothing is fetched from a CDN. Kept independent of the pages so another renderer
can be swapped in.

Look: node colour = entity type (fixed slot per type, light and dark sets from the chart palette), node size =
number of links, a surface-coloured ring separates overlapping nodes, labels carry a halo so they stay readable
over edges, and clicking a node dims everything except its neighbours.
"""

from __future__ import annotations

import base64
import json
import re
from collections.abc import Set as AbstractSet
from html import escape
from typing import Any

import streamlit as st

from components.charts import ACCENT, CATEGORICAL, CHROME
from components.ui import esc, theme_type

# One fixed colour slot per entity type; a type keeps its colour whichever types are on screen.
TYPE_ORDER = ("Person", "Project", "Technology", "Company", "Department", "Product", "Location", "Concept")
TYPE_COLORS = dict(zip(TYPE_ORDER, CATEGORICAL["light"], strict=True))  # light set; see type_colors() for the active one
UNKNOWN = {"light": "#8A8FA3", "dark": "#7E8296"}
EDGE = {"light": "#C4C1D8", "dark": "#4B4D68"}
# Colours the bundled neighbourhood-highlight script uses for "not related" and "second degree" nodes.
DIM = {"light": ("rgba(196,193,216,0.55)", "rgba(160,157,186,0.85)"),
       "dark": ("rgba(88,91,120,0.50)", "rgba(128,132,165,0.80)")}
FONT = "system-ui,-apple-system,Roboto,Helvetica,Arial,sans-serif"  # no spaces: pyvis strips them from the options


def type_colors(mode: str | None = None) -> dict[str, str]:
    return dict(zip(TYPE_ORDER, CATEGORICAL[mode or theme_type()], strict=True))


def _options(mode: str) -> str:
    chrome, brand = CHROME[mode], ACCENT[mode]
    halo = {"strokeWidth": 4, "strokeColor": chrome["surface"]}
    options = {
        "nodes": {"shape": "dot", "borderWidthSelected": 3,
                  "font": {"size": 14, "face": FONT, **halo}},
        "edges": {
            "width": 1.2, "selectionWidth": 1.5, "hoverWidth": 1.5,
            "arrows": {"to": {"enabled": True, "scaleFactor": 0.45}},
            "color": {"color": EDGE[mode], "highlight": brand, "hover": brand, "inherit": False},
            "smooth": {"enabled": True, "type": "continuous", "roundness": 0.35},
            "font": {"size": 11, "face": FONT, "color": chrome["muted"], "align": "middle",
                     "strokeWidth": 3, "strokeColor": chrome["surface"]},
        },
        "interaction": {"hover": True, "tooltipDelay": 120, "hideEdgesOnDrag": True, "keyboard": {"enabled": True}},
        "physics": {"barnesHut": {"gravitationalConstant": -4000, "centralGravity": 0.25, "springLength": 140,
                                  "avoidOverlap": 0.2},
                    "stabilization": {"enabled": True, "iterations": 300, "updateInterval": 25}},
    }
    return json.dumps(options, separators=(",", ":"))


def build_graph_html(nodes: list[dict[str, Any]], edges: list[dict[str, Any]], highlight: AbstractSet[str] = frozenset(),
                     height: int = 620, mode: str | None = None) -> str:
    """``highlight``: ids of the nodes in focus, drawn bigger and with a ring."""
    from pyvis.network import Network

    mode = mode or theme_type()
    chrome, brand, colors = CHROME[mode], ACCENT[mode], type_colors(mode)
    # With hundreds of edges the relationship names turn into noise: show them for a focused entity or a small
    # graph, and keep them in the hover tooltip otherwise.
    edge_labels = bool(highlight) or len(edges) <= 40
    net = Network(height=f"{height}px", width="100%", directed=True, bgcolor=chrome["surface"],
                  font_color=chrome["text"], cdn_resources="in_line",  # self-contained: no CDN fetch
                  neighborhood_highlight=True)
    net.set_options(_options(mode))
    for node in nodes:
        is_focus = node["id"] in highlight
        fill = colors.get(node["type"], UNKNOWN[mode])
        ring = brand if is_focus else chrome["surface"]
        net.add_node(
            node["id"], label=node["name"], title=escape(f"{node['type']}: {node['name']}"), shape="dot",
            color={"background": fill, "border": ring, "highlight": {"background": fill, "border": brand},
                   "hover": {"background": fill, "border": brand}},
            size=28 if is_focus else 12 + min(int(node.get("degree") or 0), 10) * 1.5,
            borderWidth=4 if is_focus else 2,
        )
    known = {n["id"] for n in nodes}
    for edge in edges:
        src, tgt = edge.get("source_id"), edge.get("target_id")
        if src in known and tgt in known:
            note = edge.get("evidence")
            tip = f"{edge['relationship']} — {note}" if note else edge["relationship"]
            net.add_edge(src, tgt, label=edge["relationship"] if edge_labels else "", title=escape(tip), arrows="to")
    html = net.generate_html(notebook=False)
    # pyvis also links Bootstrap for optional filter menus we don't use; drop every external fetch.
    html = re.sub(r'<(?:link|script)[^>]+(?:href|src)="https?://[^"]+"[^>]*>(?:</script>)?', "", html)
    html = html.replace("border: 1px solid lightgray;", "border: none;")
    html = html.replace("rgba(200,200,200,0.5)", DIM[mode][0]).replace("rgba(150,150,150,0.75)", DIM[mode][1])
    return html.replace("</head>", f"<style>html,body{{margin:0;background:{chrome['surface']}}}</style></head>", 1)


def legend_html(nodes: list[dict[str, Any]], mode: str | None = None) -> str:
    """Colour key for the entity types on screen, plus how to read the node size."""
    mode = mode or theme_type()
    colors = type_colors(mode)
    present = {n["type"] for n in nodes}
    ordered = [t for t in TYPE_ORDER if t in present] + sorted(present - set(TYPE_ORDER))
    items = "".join(f'<span><i style="background:{colors.get(t, UNKNOWN[mode])}"></i>{esc(t)}</span>' for t in ordered)
    return f'<div class="ui-legend">{items}<span class="ui-legend__note">Bigger dot = more links</span></div>'


def render_graph(nodes: list[dict[str, Any]], edges: list[dict[str, Any]], highlight: AbstractSet[str] = frozenset(),
                 height: int = 620) -> None:
    html = build_graph_html(nodes, edges, highlight, height)
    st.iframe("data:text/html;base64," + base64.b64encode(html.encode()).decode(), height=height + 4)
