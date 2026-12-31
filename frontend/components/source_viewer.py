"""Open a source: the page of a PDF with the cited sentences marked, or the passage of a document without pages.

Pictures and files are fetched with the visitor's own token when they are asked for. They are never put into
``st.cache_data``, which is shared between all visitors.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import partial
from itertools import groupby
from typing import Any, Literal

import streamlit as st

from components import ui
from services.api_client import APIError
from utils.session import get_client, handle_api_error

_HEADING = re.compile(r"#{1,6}\s+")
_TABLE_RULE = re.compile(r"[\s:|\-]+")


@dataclass(frozen=True)
class Source:
    """Where to open a document. ``page`` stays empty for files without pages (Word, text, Markdown)."""

    document_id: str
    filename: str
    page: int | None = None
    chunk_id: str | None = None
    marks: tuple[str, ...] = ()  # sentences or names to mark


# ------------------------------------------------------------------ text of a passage
def _marked(text: str, marks: Iterable[str]) -> str:
    """``text`` as HTML, with every place marked that says one of ``marks`` (which may run over a line break)."""
    places = sorted(m.span() for mark in marks if mark.split()
                    for m in re.finditer(r"\s+".join(map(re.escape, mark.split())), text, re.I))
    parts, position = [], 0
    for start, end in places:
        if end > position:
            start = max(start, position)
            parts += [ui.esc(text[position:start]), f"<mark>{ui.esc(text[start:end])}</mark>"]
            position = end
    return "".join(parts) + ui.esc(text[position:])


def _table(lines: Sequence[str], marks: Sequence[str]) -> str:
    rows = [[cell.strip() for cell in line.strip().strip("|").split("|")] for line in lines]
    header = len(lines) > 1 and _TABLE_RULE.fullmatch(lines[1]) is not None
    html = []
    for i, row in enumerate(rows):
        if header and i == 1:
            continue
        tag = "th" if header and i == 0 else "td"
        text = " | ".join(cell for cell in row if cell)  # how a table row is quoted
        hit = ' class="is-marked"' if any(" | " in mark and text.startswith(mark) for mark in marks) else ""
        html.append(f"<tr{hit}>" + "".join(f"<{tag}>{_marked(cell, marks)}</{tag}>" for cell in row) + "</tr>")
    return f"<table>{''.join(html)}</table>"


def passage_html(text: str, marks: Sequence[str] = ()) -> str:
    """A passage as it was indexed: headings, paragraphs and tables. All of its text is escaped."""

    def kind(line: str) -> str:
        return "table" if line.lstrip().startswith("|") else "heading" if _HEADING.match(line) else "text"

    parts = []
    for what, group in groupby(text.split("\n"), key=kind):
        lines = list(group)
        if what == "table":
            parts.append(_table(lines, marks))
        elif what == "heading":
            parts += [f"<h5>{_marked(_HEADING.sub('', line, count=1), marks)}</h5>" for line in lines]
        elif body := "\n".join(lines).strip():
            parts.append(f"<p>{_marked(body, marks)}</p>")
    return f'<div class="ui-passage">{"".join(parts)}</div>'


# ------------------------------------------------------------------ dialog
def download_button(document_id: str, filename: str, *, key: str, width: Literal["content", "stretch"] = "content") -> None:
    """Save the original file. It is fetched after the click, in a thread without a Streamlit session."""
    st.download_button("Download", data=partial(get_client().document_file, document_id), file_name=filename, key=key,
                       icon=":material/download:", width=width, on_click="ignore", help="The original file, as uploaded")


def _go(**place: Any) -> None:
    st.session_state["viewer_place"] = place


def _controls(source: Source, where: str, unit: str, previous: dict[str, Any] | None, following: dict[str, Any] | None,
              *, stored: bool = True) -> None:
    """One row: back, where we are, forward - and the download, if the file is still ``stored``."""
    st.button("Previous", icon=":material/chevron_left:", key="viewer-previous", help=f"Previous {unit}",
              disabled=previous is None, on_click=_go, kwargs=previous or {})
    st.markdown(where, width="content")
    st.button("Next", icon=":material/chevron_right:", icon_position="right", key="viewer-next", help=f"Next {unit}",
              disabled=following is None, on_click=_go, kwargs=following or {})
    if stored:
        st.space("stretch")
        download_button(source.document_id, source.filename, key="viewer-download")


def _explain(exc: APIError) -> str:
    if exc.code == "DOCUMENT_NOT_FOUND":
        return "This document has been deleted, or you can no longer see it."
    return exc.message if exc.status < 500 else str(exc)  # with the request id only if something broke


def _show_page(source: Source, page: int, bar: Any) -> None:
    with st.spinner("Opening the page…"):
        picture = get_client().page_picture(source.document_id, page, list(source.marks))
    with bar:
        _controls(source, f"Page {page} of {picture.page_count}", "page", {"page": page - 1} if page > 1 else None,
                  {"page": page + 1} if page < picture.page_count else None)
    if source.marks and page == source.page and not picture.marked:  # for example a scan: there is no text to mark
        st.caption("The place could not be marked on this page. It reads:")
        st.html(f'<ul class="ui-evid">{"".join(f"<li><p>{ui.esc(mark)}</p></li>" for mark in source.marks)}</ul>')
    st.image(picture.png, width="stretch")


def _show_passage(source: Source, chunk_id: str | None, bar: Any, *, stored: bool = True) -> None:
    try:
        passage = get_client().passage(source.document_id, chunk_id)
    except APIError as exc:
        if exc.code != "PASSAGE_NOT_FOUND" or chunk_id is None:
            raise
        st.info("The document was processed again since this answer, so it is shown from the beginning.")
        passage = get_client().passage(source.document_id)
    places = [{"chunk_id": passage[key], "stored": stored} if passage.get(key) else None for key in ("previous_id", "next_id")]
    with bar:
        _controls(source, f"Section: {ui.md(passage['section'])}" if passage.get("section") else "Passage", "passage", *places,
                  stored=stored)
    st.html(passage_html(passage["text"], source.marks))


def open_source(source: Source) -> None:
    """Show ``source`` in a dialog. Call this in the run in which its button was clicked."""
    _go(page=source.page, chunk_id=source.chunk_id)

    @st.dialog(ui.md(source.filename), width="medium", icon=":material/description:")
    def viewer() -> None:
        place = st.session_state.get("viewer_place") or {}
        page, chunk_id = place.get("page"), place.get("chunk_id")
        bar = st.container(horizontal=True, vertical_alignment="center", gap="small", key="viewer-bar")
        try:
            if page is None:
                _show_passage(source, chunk_id, bar, stored=place.get("stored", True))
                return
            try:
                _show_page(source, page, bar)
            except APIError as exc:
                if exc.status not in (404, 422, 504) or exc.code == "DOCUMENT_NOT_FOUND" or not source.chunk_id:
                    raise
                st.warning(f"{_explain(exc)}. Here is the text of the passage.")  # the file is missing or cannot be drawn
                _show_passage(source, source.chunk_id, bar, stored=exc.code != "FILE_NOT_STORED")
        except APIError as exc:
            if exc.status in (401, 429):
                handle_api_error(exc)
            else:
                st.warning(_explain(exc))

    viewer()
