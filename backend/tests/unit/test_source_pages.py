"""The quotes kept with a source, and the picture of the PDF page they are marked on."""

from __future__ import annotations

import asyncio
import hashlib
from pathlib import Path

import pymupdf
import pytest

from app.agents.nodes.common import supporting_quotes
from app.core.errors import NotFoundError
from app.ingestion import page_image
from app.ingestion.page_image import MAX_PIXELS, PageError, draw, find_passage, marks, tokens
from app.services.page_view import PageRenderer, PageRenderError, PageRenderTimeout

PASSAGE = """## Team

Rahul manages Project Alpha. The project started in 2023. Rahul also manages Project Beta.

Table 1: Who works where

| Name | Role | Team |
| --- | --- | --- |
| Neha | Data Engineer | Platform |
| Amit | Analyst | Finance |

Project Beta uses Neo4j for its knowledge graph."""


def quotes(answer: str, question: str = "", text: str = PASSAGE, index: int = 1) -> list[str]:
    return supporting_quotes(answer, question, {"index": index, "full_text": text})


# ------------------------------------------------------------------ quotes
def test_quotes_are_the_sentences_behind_the_claims() -> None:
    assert quotes("Rahul manages Project Alpha. [1]") == ["Rahul manages Project Alpha."]
    # In the order of the passage, whatever the order of the claims.
    assert quotes("Project Beta uses Neo4j. [1]\nProject Alpha is managed by Rahul. [1]") == [
        "Rahul manages Project Alpha.", "Project Beta uses Neo4j for its knowledge graph."]
    # A claim that cites another source says nothing about this one.
    assert quotes("Rahul manages Project Alpha. [2] Project Beta uses Neo4j. [1]") == [
        "Project Beta uses Neo4j for its knowledge graph."]


def test_a_table_row_is_quoted_without_header_and_caption() -> None:
    assert quotes("Neha is a Data Engineer. [1]") == ["Neha | Data Engineer | Platform"]
    assert quotes("The name, role and team are listed. [1]") == []


def test_quotes_for_an_answer_in_hindi() -> None:
    assert quotes("Rahul, Project Alpha को मैनेज करते हैं। [1]", "Who manages Project Alpha?") == ["Rahul manages Project Alpha."]
    # No word in common with the passage: the question decides.
    assert quotes("हाँ, यह सही है। [1]", "Does Project Beta use Neo4j?") == ["Project Beta uses Neo4j for its knowledge graph."]
    assert quotes("हाँ, यह सही है। [1]", "What is the weather like?") == []


def test_quotes_are_limited() -> None:
    many = " ".join(f"Rahul manages Project P{i}." for i in range(9))
    assert len(quotes("\n".join(f"Rahul manages Project P{i}. [1]" for i in range(9)), text=many)) == 3
    long = "Rahul manages " + "a very important project and " * 40 + "Project Alpha."
    quote, = quotes("Rahul manages an important project. [1]", text=long)
    assert 380 < len(quote) <= 400 and long.startswith(quote) and long[len(quote)] == " "  # cut between two words


# ------------------------------------------------------------------ finding a sentence on a page
def test_a_sentence_is_found_despite_different_spelling_on_the_page() -> None:
    assert tokens("The ﬁle “Node.js”, v2 | done_") == ["the", "file", "node", "js", "v2", "done"]
    page = tokens("Intro. Kafka is a distributed event streaming plat- form. It is fast.")
    assert [page[i] for i in find_passage(page, tokens("Kafka is a distributed event streaming platform."))] == [
        "kafka", "is", "a", "distributed", "event", "streaming"]
    assert find_passage(page, tokens("Neo4j is a graph database that stores nodes and edges.")) == []
    assert find_passage(page, []) == []


def test_a_name_has_to_match_exactly_and_is_found_everywhere() -> None:
    page = tokens("Project Alpha and Project Beta. Later: project alpha, Alphabet.")
    assert find_passage(page, tokens("Project Alpha")) == [0, 1, 6, 7]
    assert find_passage(page, tokens("Project Gamma")) == []


def test_marks_are_one_box_per_line() -> None:
    words = [(10, 10, 40, 20, "Node.js", 0, 0, 0), (45, 9, 80, 21, "runs", 0, 0, 1), (10, 30, 50, 40, "JavaScript.", 0, 1, 0),
             (10, 50, 50, 60, "Other", 1, 0, 0)]
    assert marks(words, ["Node.js runs JavaScript"]) == [(10, 9, 80, 21), (10, 30, 50, 40)]
    assert marks(words, ["Something else entirely here"]) == marks(words, []) == marks([], ["Node.js"]) == []


# ------------------------------------------------------------------ drawing
@pytest.fixture
def pdf(tmp_path: Path) -> Path:
    path = tmp_path / "two pages.pdf"
    with pymupdf.open() as document:
        for text in ("Nothing to see here.", "Rahul manages Project Alpha."):
            document.new_page().insert_text((72, 100), text)
        document.save(path)
    return path


def _yellow(png: bytes) -> int:
    picture = pymupdf.Pixmap(png)
    return sum(count for colour, count in picture.color_count(colors=True).items() if colour[0] > 200 and colour[2] < 120)


def test_drawing_a_page(pdf: Path) -> None:
    before = hashlib.sha256(pdf.read_bytes()).hexdigest()
    info, marked = draw(str(pdf), 2, ["Rahul manages Project Alpha."], 900)
    assert info == {"page_count": 2, "marked": True} and pymupdf.Pixmap(marked).width == 900 and _yellow(marked) > 1000
    info, plain = draw(str(pdf), 1, ["Rahul manages Project Alpha."], 900)
    assert info["marked"] is False and _yellow(plain) == 0
    assert hashlib.sha256(pdf.read_bytes()).hexdigest() == before


def test_a_giant_page_gives_a_picture_of_normal_size(tmp_path: Path) -> None:
    with pymupdf.open() as document:
        document.new_page(width=600, height=14_000)
        document.save(tmp_path / "long.pdf")
    picture = pymupdf.Pixmap(draw(str(tmp_path / "long.pdf"), 1, [], 1600)[1])
    assert picture.width * picture.height <= MAX_PIXELS * 1.01


def test_pages_that_cannot_be_drawn(pdf: Path, tmp_path: Path) -> None:
    (tmp_path / "text.pdf").write_text("This is no PDF")
    with pymupdf.open(pdf) as document:
        document.save(tmp_path / "locked.pdf", encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="secret", owner_pw="secret")
    for name, page, expected in (("two pages.pdf", 3, "PAGE_NOT_FOUND"), ("two pages.pdf", 0, "PAGE_NOT_FOUND"),
                                 ("text.pdf", 1, "UNREADABLE"), ("locked.pdf", 1, "UNREADABLE"),
                                 ("missing.pdf", 1, "UNREADABLE")):
        with pytest.raises(PageError) as error:
            draw(str(tmp_path / name), page, [], 900)
        assert error.value.code == expected, name


# ------------------------------------------------------------------ the process of its own
@pytest.fixture
def processes(monkeypatch) -> list[tuple[asyncio.subprocess.Process, dict[str, str]]]:
    started = []
    original = asyncio.create_subprocess_exec

    async def start(*args, **kwargs):
        process = await original(*args, **kwargs)
        started.append((process, kwargs["env"]))
        return process

    monkeypatch.setattr(asyncio, "create_subprocess_exec", start)
    return started


async def test_a_page_is_drawn_outside_the_api_process(pdf: Path, processes, monkeypatch) -> None:
    monkeypatch.setenv("JWT_SECRET_KEY", "do-not-hand-over")
    monkeypatch.setenv("OPENAI_API_KEY", "do-not-hand-over")
    renderer = PageRenderer()
    first, second = await asyncio.gather(renderer.draw(pdf, 2, ["Rahul manages Project Alpha."], 600), renderer.draw(pdf, 1, [], 600))
    assert (first.page_count, first.marked, second.marked) == (2, True, False) and first.png.startswith(b"\x89PNG")
    with pytest.raises(NotFoundError) as error:
        await renderer.draw(pdf, 9, [], 600)
    assert error.value.code == "PAGE_NOT_FOUND"
    assert len(processes) == 3 and all("do-not-hand-over" not in env.values() for _, env in processes)


async def test_a_page_that_takes_too_long_is_stopped(pdf: Path, processes) -> None:
    with pytest.raises(PageRenderTimeout):
        await PageRenderer(timeout_seconds=0.001).draw(pdf, 1, [], 600)
    assert processes[0][0].returncode is not None  # nothing keeps running


async def test_a_client_that_leaves_stops_the_drawing(pdf: Path, processes) -> None:
    request = asyncio.ensure_future(PageRenderer().draw(pdf, 1, [], 600))
    while not processes:
        await asyncio.sleep(0.001)
    request.cancel()
    with pytest.raises(asyncio.CancelledError):
        await request
    assert processes[0][0].returncode is not None


async def test_a_broken_file_or_a_crash_is_a_clear_error(tmp_path: Path, pdf: Path, monkeypatch) -> None:
    (tmp_path / "broken.pdf").write_bytes(b"%PDF-1.7\nnothing useful")
    with pytest.raises(PageRenderError):
        await PageRenderer().draw(tmp_path / "broken.pdf", 1, [], 600)

    async def crashed(self, request: bytes) -> tuple[int, bytes]:
        return -11, b""

    monkeypatch.setattr(PageRenderer, "_run", crashed)
    with pytest.raises(PageRenderError):
        await PageRenderer().draw(pdf, 1, [], 600)


def test_the_drawing_module_stays_light() -> None:
    """It is started once for every page: importing the application would cost seconds and hand it the settings."""
    source = Path(page_image.__file__).read_text()
    assert "from app" not in source and "import app" not in source
