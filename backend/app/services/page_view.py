"""Pictures of PDF pages, so that a cited source can be checked against the original document.

Every page is drawn by a separate process (``app/ingestion/page_image.py`` explains why). It gets a time limit, a memory
limit and an environment without the API's secrets, because the PDF it opens came from an upload.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path

from app.core.errors import AppError, NotFoundError
from app.core.logging import get_logger

logger = get_logger(__name__)

BACKEND_ROOT = Path(__file__).resolve().parents[2]
_KEEP_ENV = ("PATH", "PYTHONPATH", "VIRTUAL_ENV", "LD_LIBRARY_PATH", "LANG", "LC_ALL", "TMPDIR", "HOME")


class PageRenderError(AppError):
    code, status_code, message = "PAGE_RENDER_FAILED", 422, "This page could not be drawn. Download the original instead"


class PageRenderTimeout(AppError):
    code, status_code, message = "PAGE_RENDER_TIMEOUT", 504, "This page took too long to draw. Download the original instead"


@dataclass(frozen=True)
class PagePicture:
    png: bytes
    page_count: int
    marked: bool  # at least one of the requested sentences was found on the page


class PageRenderer:
    def __init__(self, parallel: int = 2, timeout_seconds: float = 20.0) -> None:
        self.parallel = parallel
        self.timeout = timeout_seconds
        self._semaphore: asyncio.Semaphore | None = None

    def _slot(self) -> asyncio.Semaphore:
        if self._semaphore is None:
            self._semaphore = asyncio.Semaphore(self.parallel)
        return self._semaphore

    async def draw(self, path: Path, page: int, highlight: list[str], width: int) -> PagePicture:
        request = json.dumps({"path": str(path), "page": page, "highlight": highlight, "width": width}).encode()
        async with self._slot():
            code, out = await self._run(request)
        head, _, png = out.partition(b"\n")
        try:
            header = json.loads(head)
        except ValueError:
            header = {}
        if header.get("error") == "PAGE_NOT_FOUND":
            raise NotFoundError("This document has no such page", code="PAGE_NOT_FOUND")
        if code != 0 or "error" in header or not png:
            logger.warning("page_render_failed", extra={"exit_code": code, "error": header.get("error")})
            raise PageRenderError()
        return PagePicture(png, int(header["page_count"]), bool(header["marked"]))

    async def _run(self, request: bytes) -> tuple[int, bytes]:
        process = await asyncio.create_subprocess_exec(
            sys.executable, "-m", "app.ingestion.page_image", cwd=BACKEND_ROOT,
            env={k: v for k, v in os.environ.items() if k in _KEEP_ENV},
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
        )
        try:
            out, _ = await asyncio.wait_for(process.communicate(request), self.timeout)
        except TimeoutError as exc:
            logger.warning("page_render_timeout")
            raise PageRenderTimeout() from exc
        finally:  # timed out, or the client went away: never leave the process behind
            if process.returncode is None:
                with contextlib.suppress(ProcessLookupError):
                    process.kill()
                await process.wait()
        return process.returncode or 0, out
