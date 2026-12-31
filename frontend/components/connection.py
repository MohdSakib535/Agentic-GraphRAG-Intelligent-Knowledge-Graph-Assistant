"""How two entities are connected: the shortest chains of facts between them, drawn and in words."""

from __future__ import annotations

from typing import Any

import streamlit as st

from components import ui
from components.citations import source_label
from components.graph import UNKNOWN, legend_html, render_graph, type_colors
from components.source_viewer import Source, open_source

SHOWN = 3  # connections shown at once; the others are folded away


def _verb(step: dict[str, Any]) -> str:
    return str(step["relationship"]).replace("_", " ").lower()  # "REPORTS_TO" -> "reports to"


def _dot(kind: str) -> str:
    return f'<i style="background:{type_colors().get(kind, UNKNOWN[ui.theme_type()])}"></i>'


def chain_html(path: dict[str, Any]) -> str:
    """``Rahul — manages → Project Alpha``. The arrow shows the direction of the fact, which can be against the walk."""
    nodes = path["nodes"]
    parts = []
    for i, node in enumerate(nodes):
        parts.append(f'<span class="ui-node" title="{ui.esc(node["type"])}">{_dot(node["type"])}{ui.esc(node["name"])}</span>')
        if i < len(path["steps"]):
            step = path["steps"][i]
            forward = step.get("source_id") == node["id"]
            verb = ui.esc(_verb(step))
            parts.append(f'<span class="ui-link">{f"{verb} →" if forward else f"← {verb}"}</span>')
    return f'<div class="ui-chain">{"".join(parts)}</div>'


@st.fragment  # opening a source must not run the whole page again
def _steps(path: dict[str, Any], key: str) -> None:
    for i, step in enumerate(path["steps"]):
        where = step.get("stated_in")
        with st.container(horizontal=True, vertical_alignment="center", key=f"sources-step-{key}-{i}"):
            evidence = f'<p>“{ui.esc(step["evidence"])}”</p>' if step.get("evidence") else ""
            st.html(f'<ul class="ui-evid"><li><div class="ui-evid__head">{ui.esc(step["source"])} {ui.esc(_verb(step))} '
                    f'{ui.esc(step["target"])}</div>{evidence}</li></ul>')
            if where is None:
                st.html(ui.chip("Added by hand" if step.get("manual") else "Knowledge graph", "neutral", "edit_note"))
            elif st.button(ui.md(source_label(where)), key=f"open-step-{key}-{i}", icon=":material/find_in_page:",
                           help="Open the document at this place"):
                open_source(Source(document_id=where["document_id"], filename=where.get("source_filename") or "Document",
                                   page=where.get("page_number"), chunk_id=where["chunk_id"],
                                   marks=(step["evidence"],) if step.get("evidence") else (step["source"], step["target"])))


def _summary(result: dict[str, Any]) -> str:
    hops, total = result["hops"], result["total"]
    text = "directly connected" if hops == 1 else f"connected in {hops} steps"
    ways = f" There are {total} equally short ways" if total > 1 else ""
    if ways:
        ways += f"; these are the {len(result['paths'])} clearest." if total > len(result["paths"]) else "."
    return f"**{ui.md(result['source']['name'])}** and **{ui.md(result['target']['name'])}** are {text}.{ways}"


def render_connection(result: dict[str, Any]) -> None:
    source, target = result["source"], result["target"]
    if not result["connected"]:
        longest = result["max_hops"]
        ui.empty_state("link_off", f"No connection between {source['name']} and {target['name']}",
                       ("Your documents state no fact about these two together." if longest == 1 else
                        f"Your documents state no chain of up to {longest} facts between them.")
                       + (" Allow a longer chain to look further." if longest < 6 else ""))
        return
    st.markdown(f":material/route: {_summary(result)}")
    paths = result["paths"]
    nodes = {node["id"]: node for path in paths for node in path["nodes"]}
    steps = [step for path in paths for step in path["steps"]]
    edges = {(s["source_id"], s["relationship"], s["target_id"]): s for s in steps}
    for node in nodes.values():
        node["degree"] = sum(node["id"] in (s["source_id"], s["target_id"]) for s in edges.values())
    with st.container(border=True):
        st.html(legend_html(list(nodes.values())))
        render_graph(list(nodes.values()), list(edges.values()), highlight={source["id"], target["id"]}, height=360)

    def show(some: list[dict[str, Any]], first: int) -> None:
        for number, path in enumerate(some, start=first):
            with st.container(border=True):
                st.html(chain_html(path))
                _steps(path, f"{source['id']}-{target['id']}-{number}")

    show(paths[:SHOWN], 1)
    if rest := paths[SHOWN:]:
        with st.expander(f"{len(rest)} more {'way' if len(rest) == 1 else 'ways'}", icon=":material/alt_route:"):
            show(rest, SHOWN + 1)
