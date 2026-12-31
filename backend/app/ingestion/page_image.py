"""Draw one PDF page as a picture, with the cited sentences marked.

This module is run as a short-lived process of its own (see ``app/services/page_view.py``), for three reasons:

* drawing keeps Python's global lock, so one heavy page would freeze the whole API for seconds;
* PyMuPDF must not be used from several threads at once;
* the file is untrusted input for a C library - a crash or a runaway page has to stay outside the API process.

Protocol: one JSON object on stdin (``path``, ``page``, ``highlight``, ``width``); on stdout one line of JSON
(``page_count`` and ``marked``, or ``error``) followed by the PNG bytes. The stored file is never changed.

Keep the imports light: only the standard library and PyMuPDF.
"""

from __future__ import annotations

import contextlib
import json
import math
import os
import re
import sys
import unicodedata
from difflib import SequenceMatcher
from typing import Any

MAX_PIXELS = 8_000_000
CPU_SECONDS = 20
MEMORY_BYTES = 2 * 1024**3
MARK_COLOUR = (1.0, 0.84, 0.25)
_TOKEN = re.compile(r"[^\W_]+")


class PageError(Exception):
    """``code`` is one of PAGE_NOT_FOUND, UNREADABLE."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def tokens(text: str) -> list[str]:
    """Letters and digits only: spacing, punctuation, table bars and ligatures differ between a page and its text."""
    return _TOKEN.findall(unicodedata.normalize("NFKC", text).casefold())


def find_passage(page: list[str], passage: list[str]) -> list[int]:
    """Positions in ``page`` that hold ``passage``; empty when too little of it is there to be sure.

    A short text (a name) has to match exactly and is marked wherever it occurs. A sentence may have small gaps,
    because the reading order of a page is not always the order of its text.
    """
    if not passage:
        return []
    if len(passage) < 4:
        starts = [i for i in range(len(page) - len(passage) + 1) if page[i : i + len(passage)] == passage]
        return [i + k for i in starts for k in range(len(passage))]
    blocks = [b for b in SequenceMatcher(None, page, passage, autojunk=False).get_matching_blocks() if b.size >= 3]
    if sum(b.size for b in blocks) < 0.6 * len(passage):
        return []
    return [b.a + k for b in blocks for k in range(b.size)]


def marks(words: list[tuple[Any, ...]], passages: list[str]) -> list[tuple[float, float, float, float]]:
    """One box per line of text to mark. ``words`` are PyMuPDF words: (x0, y0, x1, y1, text, block, line, number)."""
    page: list[str] = []
    owner: list[int] = []  # token position -> word position ("Node.js" is one word but two tokens)
    for position, word in enumerate(words):
        for token in tokens(word[4]):
            page.append(token)
            owner.append(position)
    hit = {owner[i] for passage in passages for i in find_passage(page, tokens(passage))}
    boxes: dict[tuple[int, int], list[float]] = {}
    for position in sorted(hit):
        x0, y0, x1, y1, _, block, line = words[position][:7]
        box = boxes.setdefault((block, line), [x0, y0, x1, y1])
        box[:] = [min(box[0], x0), min(box[1], y0), max(box[2], x1), max(box[3], y1)]
    return [(b[0], b[1], b[2], b[3]) for b in boxes.values()]


def draw(path: str, page: int, highlight: list[str], width: int) -> tuple[dict[str, Any], bytes]:
    import pymupdf

    try:
        document = pymupdf.open(path, filetype="pdf")
    except Exception as exc:
        raise PageError("UNREADABLE") from exc
    with document:
        if not document.is_pdf or document.needs_pass:
            raise PageError("UNREADABLE")
        count = document.page_count
        if not 1 <= page <= count:
            raise PageError("PAGE_NOT_FOUND")
        try:
            sheet = document[page - 1]
            boxes = marks(sheet.get_text("words"), highlight) if highlight else []
            if boxes:
                note = sheet.add_highlight_annot(quads=[pymupdf.Rect(b) for b in boxes])
                note.set_colors(stroke=MARK_COLOUR)
                note.update()
            size = sheet.rect
            scale = min(width / max(size.width, 1.0), math.sqrt(MAX_PIXELS / max(size.width * size.height, 1.0)))
            picture = sheet.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False, annots=True)
            return {"page_count": count, "marked": bool(boxes)}, picture.tobytes("png")
        except Exception as exc:
            raise PageError("UNREADABLE") from exc


def _limit_resources() -> None:
    with contextlib.suppress(Exception):  # not available on every platform; the caller's timeout still applies
        import resource

        resource.setrlimit(resource.RLIMIT_CPU, (CPU_SECONDS, CPU_SECONDS))
        resource.setrlimit(resource.RLIMIT_AS, (MEMORY_BYTES, MEMORY_BYTES))


def main() -> int:
    # MuPDF may print warnings to stdout: keep the real stdout for the result and send everything else to stderr.
    result = os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)
    _limit_resources()
    request = json.loads(sys.stdin.buffer.read())
    try:
        header, png = draw(str(request["path"]), int(request["page"]), list(request["highlight"]), int(request["width"]))
    except PageError as exc:
        header, png = {"error": exc.code}, b""
    with result:
        result.write(json.dumps(header).encode() + b"\n" + png)
    return 0


if __name__ == "__main__":
    sys.exit(main())
