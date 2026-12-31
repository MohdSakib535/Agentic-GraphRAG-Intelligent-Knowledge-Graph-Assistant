"""The agent in Hindi and Hinglish: with templates (no AI model) and with a (fake) model."""

from __future__ import annotations

import pytest
from agent_helpers import ask

from app.agents.nodes.common import Evidence, structural_verify
from app.agents.phrases import direct_answer, insufficient_answer, is_direct


@pytest.fixture
def llm_container(sample_graph, test_settings, stub_llm):
    from langgraph.checkpoint.memory import InMemorySaver

    from app.core.container import build_container
    from app.ingestion.embedding import HashingEmbedder

    container = build_container(stub_llm.settings, None, None, checkpointer=InMemorySaver(), reader=sample_graph,
                                embedder=HashingEmbedder(test_settings.embedding_dimensions))
    assert container.llm is not None
    return container


# ------------------------------------------------------------------ without a model
@pytest.mark.parametrize(("question", "language", "strategy", "parts"), [
    ("Project Alpha ko kaun manage karta hai?", "hinglish", "GRAPH", ["Rahul, Project Alpha ko manage karte hain. ["]),
    ("Project Alpha को कौन मैनेज करता है?", "hi", "GRAPH", ["Rahul, Project Alpha को मैनेज करते हैं। ["]),
    ("Kaun se projects Kafka use karte hain?", "hinglish", "GRAPH", ["Project Alpha mein Kafka ka use hota hai."]),
    ("Rahul ke manage kiye hue Kafka projects par kaun se developers kaam karte hain?", "hinglish", "HYBRID",
     ["Amit, Neha.", "Amit, Project Alpha par kaam karte hain."]),
    # The words of a document are quoted, not translated.
    ("Kafka kya hai?", "hinglish", "VECTOR", ["Document mein likha hai:", "Kafka is a distributed event streaming platform"]),
])
async def test_template_answers(container, question, language, strategy, parts) -> None:
    result = await ask(container, question, language=language)
    assert result["attempted_strategies"] == [strategy]
    for part in parts:
        assert part in result["answer"]
    assert result["verification"]["passed"] and result["confidence"] > 0.8
    assert result["sources"] and all(s["quotes"] for s in result["sources"])


async def test_missing_information_and_greetings(container) -> None:
    missing = await ask(container, "Project Beta ka budget kitna hai?", language="hinglish")
    assert missing["answer"] == insufficient_answer("hinglish") and missing["sources"] == [] and missing["confidence"] == 0.0
    greeting = await ask(container, "नमस्ते", language="hi")
    assert greeting["answer"] == direct_answer("hi") and greeting["retrieval_strategy"] == "DIRECT"


async def test_english_question_answered_in_hindi_and_back(container) -> None:
    hindi = await ask(container, "Who manages Project Alpha? Answer in Hindi", language="hi")
    assert hindi["standalone_question"] == "Who manages Project Alpha?" and "को मैनेज करते हैं।" in hindi["answer"]
    english = await ask(container, "Project Alpha ko kaun manage karta hai?", language="en")
    assert "Rahul manages Project Alpha." in english["answer"]


async def test_follow_ups_and_a_bare_language_request(container) -> None:
    turns = [("Project Alpha ko kaun manage karta hai?", "hinglish", "Who manages Project Alpha?", "ko manage karte hain"),
             ("us project par kaun kaam karta hai?", "hinglish", "Who works on Project Alpha?", "par kaam karte hain"),
             ("हिंदी में बताओ", "hi", "Who works on Project Alpha?", "पर काम करते हैं।"),
             ("in English please", "en", "Who works on Project Alpha?", "Amit works on Project Alpha.")]
    for question, language, understood, part in turns:
        result = await ask(container, question, conversation="follow-ups", language=language)
        assert result["standalone_question"] == understood and part in result["answer"], question
    # With nothing before it, the wish alone is answered with what the assistant can do.
    assert is_direct((await ask(container, "Hindi mein batao", language="hi"))["answer"])


async def test_the_steps_say_how_a_question_was_understood_only_if_it_changed(container) -> None:
    async def understood(question: str) -> str | None:
        return (await ask(container, question, conversation="steps"))["trace"][0]["detail"]["understood_as"]

    assert await understood("Who manages Project Alpha?") is None
    assert await understood("Who works on that project?") == "Who works on Project Alpha?"
    assert await understood("Project Alpha ko kaun manage karta hai?") == "Who manages Project Alpha?"


# ------------------------------------------------------------------ with a model
@pytest.mark.parametrize(("question", "language", "answer"), [
    ("प्रोजेक्ट अल्फा को कौन मैनेज करता है?", "hi", "Project Alpha को Rahul संभालते हैं।"),
    ("Project Alpha ko kaun sambhal raha hai aajkal?", "hinglish", "Project Alpha ko Rahul sambhalte hain."),
])
async def test_the_model_translates_the_question_and_answers(llm_container, question, language, answer) -> None:
    result = await ask(llm_container, question, language=language)
    assert result["standalone_question"] == "Who manages Project Alpha?"
    assert result["linked_entities"][0]["name"] == "Project Alpha"  # looked up again with the translated name
    assert result["answer"].startswith(answer)
    assert result["verification"]["method"] == "llm+names_and_numbers" and result["verification"]["passed"]
    assert result["confidence"] > 0.8
    assert [s["quotes"] for s in result["sources"]] == [["Rahul manages Project Alpha."]]


async def test_an_untranslated_question_falls_back_to_the_phrase_book(llm_container) -> None:
    # The stub does not know this one and hands it back in Hinglish, as a weak model would.
    result = await ask(llm_container, "Project Alpha ka manager kaun hai?", language="hinglish")
    assert result["standalone_question"] == "Who manages Project Alpha?" and "sambhalte hain" in result["answer"]


async def test_answer_survives_a_failing_verifier(llm_container, monkeypatch) -> None:
    from app.core.errors import LLMUnavailable

    original = llm_container.llm.astructured

    async def flaky(schema, messages, *, task):
        if task == "verify_answer":
            raise LLMUnavailable("down")
        return await original(schema, messages, task=task)

    monkeypatch.setattr(llm_container.llm, "astructured", flaky)
    result = await ask(llm_container, "प्रोजेक्ट अल्फा को कौन मैनेज करता है?", language="hi")
    assert result["verification"]["method"] == "names_and_numbers(llm_failed)" and result["verification"]["passed"]
    assert "Rahul" in result["answer"] and result["confidence"] < 0.8  # only names and numbers were compared


# ------------------------------------------------------------------ checking a translated answer
EVIDENCE = Evidence(
    sources=[{"index": 1, "kind": "chunk", "full_text": "Rahul manages Project Alpha. The budget is 12,500 euros."},
             {"index": 2, "kind": "chunk", "full_text": "Kafka is a streaming platform."}],
    chunks=[], facts=[], prompt_text="")


@pytest.mark.parametrize(("answer", "passed", "unsupported"), [
    ("Project Alpha को Rahul मैनेज करते हैं। [1]", True, 0),
    ("बजट 12500 यूरो है। [1]", True, 0),
    ("बजट १२५०० यूरो है। [1]", True, 0),  # Devanagari digits
    ("बजट 99000 यूरो है। [1]", False, 1),
    ("Project Alpha को Suresh मैनेज करते हैं। [1]", False, 1),
    ("Project Alpha को Kafka मैनेज करते हैं। [1]", False, 1),  # the name is in the evidence, but not in the cited part
    ("Iska manager Rahul hai. [1] Yeh ek streaming platform hai. [2]", True, 0),  # "Yeh" starts a sentence, it is no name
    ("Project Alpha को Rahul मैनेज करते हैं।", False, 0),  # no citation
    ("Project Alpha को Rahul मैनेज करते हैं। [7]", False, 0),  # a citation that does not exist
])
def test_structural_verification(answer, passed, unsupported) -> None:
    result = structural_verify(answer, EVIDENCE, 0.6)
    assert (result["passed"], len(result["unsupported_claims"])) == (passed, unsupported)
