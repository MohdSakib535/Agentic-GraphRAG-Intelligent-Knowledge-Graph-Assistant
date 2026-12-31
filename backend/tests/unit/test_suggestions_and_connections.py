"""Suggested questions, "how are these two connected?" and answering from chosen documents only."""

from __future__ import annotations

import uuid

import pytest
from agent_helpers import ask

from app.agents.phrases import insufficient_answer
from app.core.access import UNRESTRICTED, AccessScope, use_scope
from app.core.errors import NotFoundError, ValidationFailed
from app.retrieval.hinglish import to_english
from app.services.search_service import SearchService
from app.services.suggestion_service import _ORDER, QUESTIONS, SuggestionService, choose
from conftest import TENANT_A, TENANT_B


def only(graph, *filenames: str) -> AccessScope:
    """The scope of a question that is limited to these documents."""
    return AccessScope(tuple(d["id"] for d in graph.documents.values()
                             if d["tenant_id"] == TENANT_A and d["filename"] not in filenames), documents_only=True)


def entity_id(graph, name: str, tenant: str = TENANT_A) -> str:
    return next(e["id"] for e in graph.entities.values() if e["name"] == name and e["tenant_id"] == tenant)


# ------------------------------------------------------------------ suggested questions
@pytest.mark.parametrize("language", ["en", "hinglish", "hi"])
async def test_every_suggested_question_gets_an_answer(container, language) -> None:
    with use_scope(UNRESTRICTED):
        questions = await SuggestionService(container).questions(TENANT_A, UNRESTRICTED, language, 8)
    assert len(questions) == len(set(questions)) == 8
    for question in questions:
        result = await ask(container, question, language=language)
        assert result["sources"] and result["confidence"] >= 0.6, (question, result["answer"])
        assert result["answer"] != insufficient_answer(language), question


async def test_suggestions_come_only_from_what_the_caller_may_see(container, sample_graph) -> None:
    service = SuggestionService(container)
    with use_scope(UNRESTRICTED):
        other_tenant = await service.questions(TENANT_B, UNRESTRICTED, "en", 8)
        nobody = await service.questions(str(uuid.uuid4()), UNRESTRICTED, "en", 8)
    assert "Who manages Project Zeta?" in other_tenant and not any("Alpha" in q for q in other_tenant)
    assert nobody == []
    glossary = only(sample_graph, "technology-glossary.txt")
    with use_scope(glossary):
        questions = await service.questions(TENANT_A, glossary, "en", 8)
    assert questions and all(q.startswith("What is ") for q in questions)  # the glossary only explains technologies


def test_varied_choice() -> None:
    names = {"manager": ["Alpha", "Beta"], "stack": ["Alpha", "Beta"], "team": ["Alpha"], "define": ["Kafka"]}
    assert choose(names, 3) == [("manager", "Alpha"), ("stack", "Beta"), ("define", "Kafka")]  # other names where possible
    assert choose(names, 9)[3:] == [("team", "Alpha"), ("manager", "Beta"), ("stack", "Alpha")]  # then a second round
    assert choose({}, 4) == []


async def test_odd_names_are_not_suggested(container, monkeypatch) -> None:
    async def topics(tenant_id, rel_types, per_kind):
        names = ["**Alpha** [x](http://evil)", "Line\nbreak", "x" * 90, "Atlas (v2)"]
        return [{"relationship": "MANAGES", "side": "target", "type": "Project", "other_type": "Person",
                 "names": [{"name": n, "links": 1} for n in names]}]

    async def nothing(*args):
        return []

    monkeypatch.setattr(container.reader, "question_topics", topics)
    monkeypatch.setattr(container.reader, "two_step_topics", nothing)
    monkeypatch.setattr(container.reader, "defined_entities", nothing)
    assert await SuggestionService(container).questions(TENANT_A, UNRESTRICTED, "en", 8) == ["Who manages Atlas (v2)?"]


def test_every_question_exists_in_every_language() -> None:
    assert set(QUESTIONS) == {"en", "hi", "hinglish"}
    for language, questions in QUESTIONS.items():
        assert set(questions) == set(_ORDER), language
    english = {"two_steps": "Who works on projects that use Kafka?"}
    for kind in _ORDER:
        for language in ("hi", "hinglish"):  # the phrase book understands what is suggested
            asked = QUESTIONS[language][kind].format(n="Kafka")
            assert to_english(asked) == english.get(kind, QUESTIONS["en"][kind].format(n="Kafka")), asked


# ------------------------------------------------------------------ connections
async def test_connection_between_two_entities(container, sample_graph) -> None:
    service = SearchService(container)
    rahul, kafka = entity_id(sample_graph, "Rahul"), entity_id(sample_graph, "Kafka")
    with use_scope(UNRESTRICTED):
        found = await service.connection(TENANT_A, rahul, kafka, 4)
        back = await service.connection(TENANT_A, kafka, rahul, 4)
    assert found.connected and found.hops == 2 == len(found.paths[0].steps) and found.total == len(found.paths)
    for path in found.paths:
        assert (path.nodes[0].name, path.nodes[-1].name) == ("Rahul", "Kafka")
        for here, there, step in zip(path.nodes, path.nodes[1:], path.steps, strict=False):
            assert {step.source, step.target} == {here.name, there.name}  # the chain has no gap
            assert step.stated_in and step.stated_in.document_id in step.document_ids
    assert ["Rahul", "Project Alpha", "Kafka"] in [[n.name for n in p.nodes] for p in found.paths]
    assert back.hops == 2 and back.paths[0].nodes[0].name == "Kafka"


async def test_connection_limits_and_errors(container, sample_graph) -> None:
    service = SearchService(container)
    rahul, kafka = entity_id(sample_graph, "Rahul"), entity_id(sample_graph, "Kafka")
    with use_scope(UNRESTRICTED):
        short = await service.connection(TENANT_A, rahul, kafka, 1)
        assert (short.connected, short.hops, short.paths) == (False, None, [])
        with pytest.raises(ValidationFailed):
            await service.connection(TENANT_A, rahul, rahul, 4)
        for unknown in ("nope", entity_id(sample_graph, "Zed", TENANT_B)):  # an unknown id and another tenant's look the same
            with pytest.raises(NotFoundError):
                await service.connection(TENANT_A, rahul, unknown, 4)


async def test_connection_does_not_use_hidden_facts(container, sample_graph) -> None:
    amit, rahul = entity_id(sample_graph, "Amit"), entity_id(sample_graph, "Rahul")
    team = tuple(d["id"] for d in sample_graph.documents.values() if d["filename"] == "team-directory.md")
    service = SearchService(container)
    with use_scope(UNRESTRICTED):
        direct = await service.connection(TENANT_A, amit, rahul, 4)
    with use_scope(AccessScope(team)):  # only the team directory says "Amit reports to Rahul"
        around = await service.connection(TENANT_A, amit, rahul, 4)
    assert direct.hops == 1 and direct.paths[0].steps[0].relationship == "REPORTS_TO"
    assert around.hops == 2 and all(s.relationship != "REPORTS_TO" for p in around.paths for s in p.steps)


# ------------------------------------------------------------------ chosen documents
async def test_answers_from_chosen_documents_only(container, sample_graph) -> None:
    question = "Who manages Project Alpha?"
    glossary = only(sample_graph, "technology-glossary.txt")
    missing = await ask(container, question, denied=glossary.denied_document_ids, documents_only=True)
    assert missing["answer"] == insufficient_answer("en") and missing["sources"] == []
    overview = only(sample_graph, "project-overview.docx")
    found = await ask(container, question, denied=overview.denied_document_ids, documents_only=True)
    assert found["answer"].startswith("Rahul") and {s["source_filename"] for s in found["sources"]} == {"project-overview.docx"}


def test_scope_of_chosen_documents() -> None:
    ids = tuple(str(uuid.UUID(int=i)) for i in (1, 2))
    chosen, hidden = AccessScope(ids, documents_only=True), AccessScope(ids)
    assert chosen.restricted and chosen.params()["include_manual"] is False and hidden.params()["include_manual"] is True
    assert chosen.fingerprint != hidden.fingerprint  # never share a cached answer: facts added by hand differ
    assert AccessScope(documents_only=True).restricted  # every document chosen: still no facts added by hand
    assert AccessScope.from_config(chosen.to_config()) == chosen and AccessScope.from_config(hidden.to_config()) == hidden
