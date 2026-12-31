"""How two entities are connected, and the activity log of a workspace."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

SAMPLES = Path(__file__).resolve().parents[2] / "data" / "samples"
API = "/api/v1"
PASSWORD = "Str0ngPassw0rd"


class User:
    def __init__(self, client, headers: dict[str, str], email: str, user_id: str) -> None:
        self.client, self.headers, self.email, self.id = client, headers, email, user_id

    def __call__(self, method: str, path: str, **kwargs):
        return self.client.request(method, f"{API}{path}", headers=self.headers, **kwargs)

    def entity(self, name: str) -> str:
        return next(e["id"] for e in self("GET", "/graph/entities", params={"q": name}).json() if e["name"] == name)


def _session(client, tokens: dict, email: str) -> User:
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}
    return User(client, headers, email, client.get(f"{API}/auth/me", headers=headers).json()["user"]["id"])


def new_admin(client) -> User:
    email = f"act-{uuid.uuid4().hex[:10]}@example.com"
    r = client.post(f"{API}/auth/register", json={"email": email, "password": PASSWORD, "tenant_name": "Activity Corp"})
    assert r.status_code == 201, r.text
    return _session(client, r.json(), email)


def new_member(client, admin: User, groups: list[str] | None = None) -> User:
    email = f"member-{uuid.uuid4().hex[:10]}@example.com"
    r = admin("POST", "/auth/users", json={"email": email, "password": PASSWORD, "groups": groups or []})
    assert r.status_code == 201, r.text
    return _session(client, client.post(f"{API}/auth/login", json={"email": email, "password": PASSWORD}).json(), email)


def upload(user: User, name: str) -> str:
    r = user("POST", "/documents/upload", files={"file": (name, (SAMPLES / name).read_bytes())})
    assert r.status_code == 202, r.text
    return next(d["id"] for d in user("GET", "/documents").json()["items"] if d["filename"] == name)


@pytest.fixture(scope="module")
def admin(client) -> User:
    user = new_admin(client)
    user.docs = {name: upload(user, name) for name in ("project-overview.docx", "team-directory.md")}
    return user


# ------------------------------------------------------------------ connections
def test_the_shortest_connection_is_explained(admin) -> None:
    rahul, kafka = admin.entity("Rahul"), admin.entity("Kafka")
    r = admin("GET", "/graph/path", params={"source_id": rahul, "target_id": kafka})
    body = r.json()
    assert r.status_code == 200 and body["connected"] and body["hops"] == 2 and body["max_hops"] == 4
    assert (body["source"]["name"], body["target"]["name"]) == ("Rahul", "Kafka")
    walks = [[n["name"] for n in p["nodes"]] for p in body["paths"]]
    assert ["Rahul", "Project Alpha", "Kafka"] in walks and body["total"] == len(walks) == len({tuple(w) for w in walks})
    path = body["paths"][walks.index(["Rahul", "Project Alpha", "Kafka"])]
    assert [(s["source"], s["relationship"], s["target"]) for s in path["steps"]] == [
        ("Rahul", "MANAGES", "Project Alpha"), ("Project Alpha", "USES", "Kafka")]
    # Every step leads to the passage that states it.
    for step in path["steps"]:
        where = step["stated_in"]
        passage = admin("GET", f"/documents/{where['document_id']}/passage", params={"chunk_id": where["chunk_id"]}).json()
        assert step["evidence"] and step["evidence"] in " ".join(passage["text"].split())
        assert (where["source_filename"], where["page_number"]) == (passage["source_filename"], passage["page_number"])
    # The other way round the walk is reversed, the facts are not.
    back = admin("GET", "/graph/path", params={"source_id": kafka, "target_id": rahul}).json()
    assert back["hops"] == 2 and back["paths"][0]["nodes"][0]["name"] == "Kafka"
    assert all(s["target"] == "Kafka" for s in (p["steps"][0] for p in back["paths"]))


def test_connection_limits(client, admin) -> None:
    rahul, kafka = admin.entity("Rahul"), admin.entity("Kafka")
    short = admin("GET", "/graph/path", params={"source_id": rahul, "target_id": kafka, "max_hops": 1}).json()
    assert (short["connected"], short["hops"], short["paths"], short["total"]) == (False, None, [], 0)
    same = admin("GET", "/graph/path", params={"source_id": rahul, "target_id": rahul})
    assert same.status_code == 422 and same.json()["error"]["code"] == "SAME_ENTITY"
    stranger = new_admin(client)
    upload(stranger, "team-directory.md")
    theirs = stranger.entity("Kafka")
    for user, target in ((admin, "nope"), (admin, theirs), (stranger, kafka)):
        source = rahul if user is admin else user.entity("Rahul")
        r = user("GET", "/graph/path", params={"source_id": source, "target_id": target})
        assert r.status_code == 404 and r.json()["error"]["code"] == "ENTITY_NOT_FOUND"
    assert admin("GET", "/graph/path", params={"source_id": rahul, "target_id": kafka, "max_hops": 7}).status_code == 422


def test_connections_respect_hidden_documents_and_include_facts_added_by_hand(client, admin) -> None:
    amit, rahul = admin.entity("Amit"), admin.entity("Rahul")
    params = {"source_id": amit, "target_id": rahul}
    team = admin.docs["team-directory.md"]
    member = new_member(client, admin)
    assert admin("PUT", f"/documents/{team}/access", json={"access_groups": ["hr"]}).status_code == 200
    try:
        assert admin("GET", "/graph/path", params=params).json()["paths"][0]["steps"][0]["relationship"] == "REPORTS_TO"
        around = member("GET", "/graph/path", params=params).json()
        assert around["hops"] == 2  # over a shared project; the member may not know who reports to whom
        assert team not in str(around)
        fact = {"source_id": amit, "type": "RELATED_TO", "target_id": rahul}
        assert admin("POST", "/graph/relationships", json=fact).status_code == 201
        direct = member("GET", "/graph/path", params=params).json()
        step = direct["paths"][0]["steps"][0]
        assert direct["hops"] == 1 and step["manual"] is True and step["stated_in"] is None
        assert admin("POST", "/graph/relationships/delete", json=fact).status_code == 204
    finally:
        admin("PUT", f"/documents/{team}/access", json={"access_groups": []})


# ------------------------------------------------------------------ activity log
def test_activity_log_tells_who_did_what(client) -> None:
    admin = new_admin(client)
    member = new_member(client, admin)
    document = upload(member, "technology-glossary.txt")
    assert member("GET", f"/documents/{document}/file").status_code == 200
    admin("PUT", f"/documents/{document}/access", json={"access_groups": ["hr"]})
    kafka = admin.entity("Kafka")
    admin("PATCH", f"/graph/entities/{kafka}", json={"description": "Event streaming"})
    admin("DELETE", f"/documents/{document}")
    csv = admin("POST", "/datasets/upload", files={"file": ("pay.csv", b"name,pay\nA,1\nB,2\n")}).json()
    admin("DELETE", f"/datasets/{csv['id']}")
    admin("PATCH", f"/auth/users/{member.id}", json={"is_active": False})

    r = admin("GET", "/activity")
    log = r.json()
    assert r.status_code == 200 and log["total"] == len(log["items"])
    seen = [(e["label"], e["subject"], e["user"]["email"]) for e in reversed(log["items"])]
    assert seen == [
        ("Joined the workspace", None, admin.email),
        ("Added a user", member.email, admin.email),
        ("Signed in", None, member.email),
        ("Uploaded a document", "technology-glossary.txt", member.email),
        ("Downloaded a document", "technology-glossary.txt", member.email),
        ("Changed who can see a document", "technology-glossary.txt", admin.email),
        ("Edited a graph entry", "Kafka", admin.email),
        ("Deleted a document", "technology-glossary.txt", admin.email),
        ("Uploaded a CSV file", "pay.csv", admin.email),
        ("Deleted a CSV file", "pay.csv", admin.email),
        ("Changed a user", member.email, admin.email),
    ]
    assert PASSWORD not in r.text and "password_hash" not in r.text

    def actions(**params) -> list[str]:
        return [e["action"] for e in admin("GET", "/activity", params=params).json()["items"]]

    assert actions(category="documents") == ["document.delete", "document.access_changed", "document.download", "document.upload"]
    assert actions(user_id=member.id) == ["document.download", "document.upload", "auth.login"]
    assert actions(since=(datetime.now(UTC) + timedelta(minutes=5)).isoformat()) == []
    assert len(actions(since=(datetime.now(UTC) - timedelta(minutes=5)).isoformat())) == 11
    page = admin("GET", "/activity", params={"limit": 3, "offset": 9}).json()
    assert page["total"] == 11 and [e["action"] for e in page["items"]] == ["auth.user_created", "auth.register"]
    for bad in ({"category": "nonsense"}, {"limit": 500}, {"since": "yesterday"}, {"since": "2026-01-01T00:00:00"}):
        assert admin("GET", "/activity", params=bad).status_code == 422, bad


def test_activity_log_is_private_to_the_admins_of_a_workspace(client) -> None:
    admin, other = new_admin(client), new_admin(client)
    member = new_member(client, admin)
    assert member("GET", "/activity").status_code == 403 and client.get(f"{API}/activity").status_code == 401
    assert {e["user"]["email"] for e in other("GET", "/activity").json()["items"]} == {other.email}
    # Asking for a user of another workspace shows nothing.
    assert other("GET", "/activity", params={"user_id": member.id}).json()["items"] == []


def test_a_question_is_not_part_of_the_log(client) -> None:
    admin = new_admin(client)
    answer = admin("POST", "/chat", json={"message": "What is my secret question?"}).json()
    rated = admin("PUT", f"/chat/messages/{answer['message_id']}/feedback", json={"rating": -1, "comment": "private note"})
    assert rated.status_code == 200, rated.text
    r = admin("GET", "/activity")
    assert [e["action"] for e in r.json()["items"]] == ["chat.feedback", "auth.register"]
    assert r.json()["items"][0]["subject"] == "Not helpful"
    assert "secret question" not in r.text and "private note" not in r.text
