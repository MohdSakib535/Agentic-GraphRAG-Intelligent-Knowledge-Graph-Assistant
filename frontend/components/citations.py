"""The sources of an answer: numbered buttons that open the cited page, and a detailed list with the quoted sentences."""

from __future__ import annotations

from typing import Any

import streamlit as st

from components.source_viewer import Source, open_source
from components.ui import esc, md

CUT = 300  # the API sends this many characters of a passage in the list of an entity's sources


def source_label(src: dict[str, Any]) -> str:
    if src.get("kind") == "graph" and not src.get("source_filename"):
        return "knowledge graph"
    parts = [src.get("source_filename") or "document"]
    if src.get("page_number"):
        parts.append(f"page {src['page_number']}")
    if src.get("section"):
        parts.append(f"§ {src['section']}")
    return ", ".join(parts)


def _openable(src: dict[str, Any]) -> bool:
    return bool(src.get("document_id") and src.get("chunk_id"))


def _marks(src: dict[str, Any]) -> tuple[str, ...]:
    """What to mark in the document. Answers from before quotes were kept only have the start of the passage."""
    return tuple(src.get("quotes") or ([src["snippet"]] if src.get("snippet") else []))


@st.fragment  # opening a source must not run the whole page again, nor stop an answer that is being written
def render_sources(sources: list[dict[str, Any]], key: str) -> None:
    """One button per source, numbered like the [1], [2] markers in the answer. ``key`` has to be unique per answer.

    A fact without a document (added by hand) is a plain chip: there is nothing to open."""
    if not sources:
        return
    with st.container(horizontal=True, vertical_alignment="center", key=f"sources-{key}"):
        st.html('<span class="ui-label">Sources</span>', width="content")
        for src in sources:
            number = src.get("index")
            if not _openable(src):
                st.html(f'<span class="ui-chip ui-chip--neutral ui-source" title="{esc(src.get("snippet"))}">'
                        f"<b>[{esc(number)}]</b><span>{esc(source_label(src))}</span></span>", width="content")
            elif st.button(f"**{md(f'[{number}]')}** {md(source_label(src))}", key=f"open-{key}-{number}",
                           icon=":material/find_in_page:", help="Open the document at this place"):
                open_source(Source(document_id=src["document_id"], filename=src.get("source_filename") or "Document",
                                   page=src.get("page_number"), chunk_id=src["chunk_id"], marks=_marks(src)))


@st.fragment
def render_source_list(sources: list[dict[str, Any]], marks: tuple[str, ...], key: str) -> None:
    """Passages with the start of their text. Each opens the document and marks ``marks`` in it, e.g. the names of an entity."""
    for i, src in enumerate(sources):
        with st.container(key=f"sources-{key}-{i}"):
            if st.button(md(source_label(src)), key=f"open-{key}-{i}", icon=":material/find_in_page:",
                         help="Open the document at this place"):
                open_source(Source(document_id=src["document_id"], filename=src.get("source_filename") or "Document",
                                   page=src.get("page_number"), chunk_id=src.get("chunk_id"), marks=marks))
            if text := src.get("snippet"):
                if len(text) >= CUT:
                    text = f"{text.rsplit(None, 1)[0]} …"  # not in the middle of a word
                st.html(f'<ul class="ui-evid"><li><p>{esc(text)}</p></li></ul>')


def source_details_html(sources: list[dict[str, Any]]) -> str:
    items = []
    for src in sources:
        quotes = "".join(f'<div class="ui-quote">{esc(quote)}</div>' for quote in src.get("quotes") or [])
        snippet = f"<p>{esc(src['snippet'])}</p>" if src.get("snippet") else ""
        items.append(f'<li><div class="ui-evid__head"><b>[{esc(src.get("index"))}]</b>'
                     f"<span>{esc(source_label(src))}</span></div>{quotes}{snippet}</li>")
    return f'<ul class="ui-evid">{"".join(items)}</ul>'


def render_source_details(sources: list[dict[str, Any]]) -> None:
    st.html(source_details_html(sources))
