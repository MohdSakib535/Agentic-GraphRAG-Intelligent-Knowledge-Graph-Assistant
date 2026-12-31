"""Opening a cited source, answering from chosen documents only, answers in Hindi and suggested questions."""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest

SAMPLES = Path(__file__).resolve().parents[2] / "data" / "samples"
API = "/api/v1"
PASSWORD = "Str0ngPassw0rd"
FILES = ("architecture.pdf", "project-overview.docx", "team-directory.md", "technology-glossary.txt")


def _register(client) -> dict[str, str]:
    r = client.post(f"{API}/auth/register", json={"email": f"src-{uuid.uuid4().hex[:10]}@example.com", "password": PASSWORD,
                                                  "tenant_name": "Source Corp"})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _member(client, admin: dict[str, str], groups: list[str]) -> dict[str, str]:
    email = f"member-{uuid.uuid4().hex[:10]}@example.com"
    created = client.post(f"{API}/auth/users", headers=admin, json={"email": email, "password": PASSWORD, "groups": groups})
    assert created.status_code == 201, created.text
    token = client.post(f"{API}/auth/login", json={"email": email, "password": PASSWORD}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(scope="module")
def admin(client) -> dict[str, str]:
    headers = _register(client)
    for name in FILES:
        r = client.post(f"{API}/documents/upload", headers=headers, files={"file": (name, (SAMPLES / name).read_bytes())})
        assert r.status_code == 202, r.text
    return headers


@pytest.fixture(scope="module")
def docs(client, admin) -> dict[str, str]:
    return {d["filename"]: d["id"] for d in client.get(f"{API}/documents", headers=admin).json()["items"]}


def ask(client, headers: dict[str, str], message: str, **body) -> dict:
    r = client.post(f"{API}/chat", headers=headers, json={"message": message, **body})
    assert r.status_code == 200, r.text
    return r.json()


def code(response) -> tuple[int, str]:
    return response.status_code, response.json()["error"]["code"]


# ------------------------------------------------------------------ the original document
def test_download_of_the_original_file(client, admin, docs) -> None:
    for name in FILES:
        r = client.get(f"{API}/documents/{docs[name]}/file", headers=admin)
        assert r.status_code == 200 and r.content == (SAMPLES / name).read_bytes()
        assert r.headers["content-disposition"] == f'attachment; filename="{name}"'
        assert r.headers["x-content-type-options"] == "nosniff" and r.headers["cache-control"] == "no-store"


def test_a_cited_sentence_is_marked_on_its_page(client, admin, docs) -> None:
    result = ask(client, admin, "What is Kafka?", document_ids=[docs["architecture.pdf"]])
    source = next(s for s in result["sources"] if s["kind"] == "chunk")
    assert source["page_number"] == 2 and source["quotes"][0].startswith("Kafka is a distributed event streaming platform")
    url = f"{API}/documents/{source['document_id']}/pages"
    marked = client.post(f"{url}/2/image", headers=admin, json={"highlight": source["quotes"]})
    assert marked.status_code == 200 and marked.headers["content-type"] == "image/png"
    assert marked.content.startswith(b"\x89PNG") and marked.headers["x-page-count"] == "4"
    assert marked.headers["x-passage-marked"] == "true"
    plain = client.post(f"{url}/2/image", headers=admin, json={})
    other_page = client.post(f"{url}/1/image", headers=admin, json={"highlight": source["quotes"]})
    assert plain.headers["x-passage-marked"] == other_page.headers["x-passage-marked"] == "false"
    assert plain.content != marked.content
    # The stored file itself is never changed.
    assert client.get(f"{API}/documents/{docs['architecture.pdf']}/file", headers=admin).content == \
        (SAMPLES / "architecture.pdf").read_bytes()


def test_page_errors(client, admin, docs) -> None:
    pdf, text = docs["architecture.pdf"], docs["technology-glossary.txt"]
    assert code(client.post(f"{API}/documents/{pdf}/pages/99/image", headers=admin, json={})) == (404, "PAGE_NOT_FOUND")
    assert code(client.post(f"{API}/documents/{text}/pages/1/image", headers=admin, json={})) == (422, "NOT_A_PDF")
    assert client.post(f"{API}/documents/{pdf}/pages/0/image", headers=admin, json={}).status_code == 422
    assert client.post(f"{API}/documents/{pdf}/pages/1/image", headers=admin,
                       json={"highlight": ["x" * 1001]}).status_code == 422
    assert client.post(f"{API}/documents/{pdf}/pages/1/image", headers=admin, json={"width": 9000}).status_code == 422


def test_passages_of_a_document(client, admin, docs) -> None:
    source = ask(client, admin, "Who manages Project Alpha?", document_ids=[docs["project-overview.docx"]])["sources"][0]
    assert source["quotes"] == ["Rahul manages Project Alpha."] and source["page_number"] is None
    url = f"{API}/documents/{docs['project-overview.docx']}/passage"
    cited = client.get(url, headers=admin, params={"chunk_id": source["chunk_id"]}).json()
    assert source["quotes"][0] in cited["text"] and cited["source_filename"] == "project-overview.docx"
    # Walk through the whole document from its first passage.
    passage, seen = client.get(url, headers=admin).json(), []
    assert passage["previous_id"] is None
    while True:
        seen.append(passage["chunk_id"])
        if passage["next_id"] is None:
            break
        following = client.get(url, headers=admin, params={"chunk_id": passage["next_id"]}).json()
        assert following["previous_id"] == passage["chunk_id"]
        passage = following
    assert source["chunk_id"] in seen and len(seen) == len(set(seen))
    other = client.get(f"{API}/documents/{docs['team-directory.md']}/passage", headers=admin).json()["chunk_id"]
    assert code(client.get(url, headers=admin, params={"chunk_id": other})) == (404, "PASSAGE_NOT_FOUND")


def test_nobody_opens_a_document_they_may_not_see(client, admin, docs) -> None:
    secret = docs["architecture.pdf"]
    assert client.put(f"{API}/documents/{secret}/access", headers=admin, json={"access_groups": ["board"]}).status_code == 200
    try:
        outsider, insider, stranger = _member(client, admin, ["sales"]), _member(client, admin, ["board"]), _register(client)
        for headers in (outsider, stranger):
            assert code(client.get(f"{API}/documents/{secret}/file", headers=headers)) == (404, "DOCUMENT_NOT_FOUND")
            assert code(client.post(f"{API}/documents/{secret}/pages/1/image", headers=headers, json={})) == \
                (404, "DOCUMENT_NOT_FOUND")
            assert code(client.get(f"{API}/documents/{secret}/passage", headers=headers)) == (404, "DOCUMENT_NOT_FOUND")
            asked = client.post(f"{API}/chat", headers=headers, json={"message": "What is Kafka?", "document_ids": [secret]})
            assert code(asked) == (404, "DOCUMENT_NOT_FOUND")
            offered = client.get(f"{API}/chat/suggestions", headers=headers, params={"document_ids": [secret]})
            assert code(offered) == (404, "DOCUMENT_NOT_FOUND")
        assert client.get(f"{API}/documents/{secret}/file", headers=insider).status_code == 200
        assert client.post(f"{API}/documents/{secret}/pages/1/image", headers=insider, json={}).status_code == 200
    finally:
        client.put(f"{API}/documents/{secret}/access", headers=admin, json={"access_groups": []})
    for method, path in (("GET", "file"), ("POST", "pages/1/image"), ("GET", "passage")):
        assert client.request(method, f"{API}/documents/{secret}/{path}").status_code == 401


def test_a_file_that_is_gone_is_reported_clearly(client) -> None:
    from app.core.config import get_settings

    headers = _register(client)
    up = client.post(f"{API}/documents/upload", headers=headers, files={"file": ("a.md", b"# A\n\nRahul manages Project Alpha.\n")})
    document_id = up.json()["document"]["id"] if "document" in up.json() else client.get(
        f"{API}/documents", headers=headers).json()["items"][0]["id"]
    stored = list(Path(get_settings().upload_dir).rglob(f"*{document_id}*"))
    assert stored
    for path in stored:
        path.unlink()
    assert code(client.get(f"{API}/documents/{document_id}/file", headers=headers)) == (404, "FILE_NOT_STORED")


# ------------------------------------------------------------------ chosen documents
def test_answers_only_from_chosen_documents(client, admin, docs) -> None:
    question = "Who manages Project Alpha?"
    glossary, overview = docs["technology-glossary.txt"], docs["project-overview.docx"]
    missing = ask(client, admin, question, document_ids=[glossary])
    assert missing["sources"] == [] and "don't have enough information" in missing["answer"]
    assert missing["documents"] == [{"id": glossary, "filename": "technology-glossary.txt"}]
    found = ask(client, admin, question, document_ids=[overview])
    assert found["answer"].startswith("Rahul") and {s["document_id"] for s in found["sources"]} == {overview}
    assert all(c["document_id"] == overview for c in found["retrieved_chunks"])
    assert all(set(f["document_ids"]) <= {overview} for f in found["graph_evidence"])
    everywhere = ask(client, admin, question)
    assert everywhere["documents"] == [] and everywhere["answer"].startswith("Rahul")
    # The choice is kept with the answer.
    kept = client.get(f"{API}/chat/conversations/{found['conversation_id']}/messages", headers=admin).json()[-1]
    assert kept["trace"]["documents"] == [{"id": overview, "filename": "project-overview.docx"}]


def test_facts_added_by_hand_are_no_part_of_a_chosen_document(client, admin, docs) -> None:
    def entity(name: str) -> str:
        return next(e["id"] for e in client.get(f"{API}/graph/entities", headers=admin, params={"q": name}).json()
                    if e["name"] == name)

    # No sample document says this.
    fact = {"source_id": entity("Neha"), "type": "MANAGES", "target_id": entity("Project Beta")}
    added = client.post(f"{API}/graph/relationships", headers=admin, json=fact)
    assert added.status_code == 201, added.text
    try:
        question = "Which projects does Neha manage?"
        everywhere = ask(client, admin, question)
        assert everywhere["answer"].startswith("Project Beta")
        limited = ask(client, admin, question, document_ids=[docs["project-overview.docx"]])
        assert all((f["source"], f["target"]) != ("Neha", "Project Beta") for f in limited["graph_evidence"])
        assert "Neha manages" not in limited["answer"]
    finally:
        assert client.post(f"{API}/graph/relationships/delete", headers=admin, json=fact).status_code == 204


def test_a_wrong_choice_changes_nothing(client, admin) -> None:
    before = len(client.get(f"{API}/chat/conversations", headers=admin).json())
    for path in ("chat", "chat/stream"):
        r = client.post(f"{API}/{path}", headers=admin, json={"message": "Hi", "document_ids": [str(uuid.uuid4())]})
        assert code(r) == (404, "DOCUMENT_NOT_FOUND")
    assert len(client.get(f"{API}/chat/conversations", headers=admin).json()) == before
    too_many = client.post(f"{API}/chat", headers=admin, json={"message": "Hi", "document_ids": [str(uuid.uuid4())] * 51})
    assert too_many.status_code == 422


# ------------------------------------------------------------------ Hindi and Hinglish
def test_answers_follow_the_language_of_the_question(client, admin) -> None:
    first = ask(client, admin, "Project Alpha ko kaun manage karta hai?")
    assert first["language"] == "hinglish" and "Rahul, Project Alpha ko manage karte hain." in first["answer"]
    assert first["understood_as"] == "Who manages Project Alpha?"
    conversation = first["conversation_id"]
    hindi = ask(client, admin, "हिंदी में बताओ", conversation_id=conversation)
    assert hindi["language"] == "hi" and "Rahul, Project Alpha को मैनेज करते हैं।" in hindi["answer"]
    # A bare name says nothing about the language: the conversation goes on in Hindi.
    name = ask(client, admin, "Kafka?", conversation_id=conversation)
    assert name["language"] == "hi"
    fixed = ask(client, admin, "Kafka kya hai?", conversation_id=conversation, language="en")
    assert fixed["language"] == "en" and "Document mein likha hai" not in fixed["answer"]
    history = client.get(f"{API}/chat/conversations/{conversation}/messages", headers=admin).json()
    assert [m["trace"]["language"] for m in history if m["role"] == "assistant"] == ["hinglish", "hi", "hi", "en"]
    assert client.post(f"{API}/chat", headers=admin, json={"message": "Hi", "language": "fr"}).status_code == 422


def test_cached_answers_are_kept_apart(client, admin, docs) -> None:
    question = "Which projects use Neo4j?"
    english = ask(client, admin, question)
    hindi = ask(client, admin, question, language="hi")
    limited = ask(client, admin, question, document_ids=[docs["project-overview.docx"]])
    assert not (english["cached"] or hindi["cached"] or limited["cached"])
    again = ask(client, admin, question, language="hi")
    assert again["cached"] and again["answer"] == hindi["answer"] != english["answer"] and again["language"] == "hi"
    assert again["understood_as"] == hindi["understood_as"] == question
    limited_again = ask(client, admin, question, document_ids=[docs["project-overview.docx"]])
    assert limited_again["cached"] and limited_again["documents"] == limited["documents"] != []


# ------------------------------------------------------------------ suggested questions
@pytest.mark.parametrize("language", ["en", "hinglish", "hi"])
def test_suggested_questions_have_answers(client, admin, language) -> None:
    r = client.get(f"{API}/chat/suggestions", headers=admin, params={"language": language, "limit": 8})
    questions = r.json()["questions"]
    assert r.status_code == 200 and len(questions) == len(set(questions)) == 8
    for question in questions:
        result = ask(client, admin, question)
        assert result["sources"] and result["confidence"] >= 0.6, (question, result["answer"])


def test_suggestions_follow_the_documents(client, admin, docs) -> None:
    assert client.get(f"{API}/chat/suggestions", headers=_register(client)).json() == {"questions": []}
    chosen = client.get(f"{API}/chat/suggestions", headers=admin, params={"document_ids": [docs["technology-glossary.txt"]]})
    questions = chosen.json()["questions"]
    assert questions and all(q.startswith("What is ") for q in questions)
    for question in questions:
        assert ask(client, admin, question, document_ids=[docs["technology-glossary.txt"]])["sources"], question
