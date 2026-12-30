"""Citation rendering: numbered source chips under an answer, and a detailed list with snippets."""

from __future__ import annotations

from typing import Any

import streamlit as st

from components.ui import esc


def source_label(src: dict[str, Any]) -> str:
    if src.get("kind") == "graph" and not src.get("source_filename"):
        return "knowledge graph"
    parts = [src.get("source_filename") or "document"]
    if src.get("page_number"):
        parts.append(f"page {src['page_number']}")
    if src.get("section"):
        parts.append(f"§ {src['section']}")
    return ", ".join(parts)


def source_chips_html(sources: list[dict[str, Any]]) -> str:
    """Numbered chips that match the [1], [2] markers in the answer. The snippet is the hover text."""
    chips = []
    for src in sources:
        tip = f' title="{esc(src["snippet"])}"' if src.get("snippet") else ""
        chips.append(f'<span class="ui-chip ui-chip--neutral ui-source"{tip}><b>[{esc(src.get("index"))}]</b>'
                     f"<span>{esc(source_label(src))}</span></span>")
    return f'<div class="ui-chips"><span class="ui-label">Sources</span>{"".join(chips)}</div>' if chips else ""


def render_source_chips(sources: list[dict[str, Any]]) -> None:
    if html := source_chips_html(sources):
        st.html(html)


def source_details_html(sources: list[dict[str, Any]]) -> str:
    items = []
    for src in sources:
        snippet = f"<p>{esc(src['snippet'])}</p>" if src.get("snippet") else ""
        items.append(f'<li><div class="ui-evid__head"><b>[{esc(src.get("index"))}]</b>'
                     f"<span>{esc(source_label(src))}</span></div>{snippet}</li>")
    return f'<ul class="ui-evid">{"".join(items)}</ul>'


def render_source_details(sources: list[dict[str, Any]]) -> None:
    st.html(source_details_html(sources))
