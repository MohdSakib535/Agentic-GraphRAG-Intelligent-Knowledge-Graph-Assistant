"""Login-page demo workspace: one call creates the demo user + sample corpus and returns working credentials."""

from __future__ import annotations

API = "/api/v1"


def test_demo_setup_creates_a_working_demo_workspace(client) -> None:
    first = client.post(f"{API}/demo/setup")
    assert first.status_code == 202, first.text
    body = first.json()
    assert body["ready"] and body["email"] == "demo@techcorp.com" and body["password"]
    # Celery is eager in tests, so the queued sample documents are already ingested.
    assert body["documents"]["total"] == 4 and body["documents"]["completed"] == 4

    login = client.post(f"{API}/auth/login", json={"email": body["email"], "password": body["password"]})
    assert login.status_code == 200, login.text
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    assert client.get(f"{API}/documents", headers=headers).json()["total"] == 4
    assert client.get(f"{API}/auth/me", headers=headers).json()["user"]["role"] == "admin"

    again = client.post(f"{API}/demo/setup").json()  # idempotent: nothing new is queued
    assert again["queued_documents"] == 0 and again["documents"]["total"] == 4
    assert client.get(f"{API}/demo").json() == {k: v for k, v in again.items() if k != "queued_documents"}


def test_demo_endpoints_do_not_exist_in_production(client) -> None:
    from app.core.config import Settings, get_settings

    prod = Settings(environment="production", jwt_secret_key="x" * 40, cors_origins=["https://a.example"])
    client.app.dependency_overrides[get_settings] = lambda: prod
    try:
        assert client.get(f"{API}/demo").status_code == 404
        assert client.post(f"{API}/demo/setup").status_code == 404
    finally:
        client.app.dependency_overrides.pop(get_settings, None)
