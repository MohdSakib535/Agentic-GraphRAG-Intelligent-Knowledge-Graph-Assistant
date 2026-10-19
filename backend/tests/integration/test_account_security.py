"""Security fixes: email verification, password reset with session revocation, owner-only destructive actions,
and workspace quotas (real PostgreSQL / Redis, mail delivered to the outbox)."""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest
from mail_outbox import confirm_latest_verification, latest_token

API = "/api/v1"
PASSWORD = "Str0ngPassw0rd"
SAMPLES = Path(__file__).resolve().parents[2] / "data" / "samples"


def _h(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _register(client, tenant: str = "Sec Corp") -> tuple[str, dict]:
    email = f"sec-{uuid.uuid4().hex[:8]}@example.com"
    r = client.post(f"{API}/auth/register", json={"email": email, "password": PASSWORD, "tenant_name": tenant})
    assert r.status_code == 201, r.text
    return email, r.json()


@pytest.fixture
def settings():
    from app.core.config import get_settings

    s = get_settings()
    saved = s.model_dump()
    yield s
    for key in ("require_email_verification", "quota_max_documents", "quota_daily_questions", "quota_max_storage_mb"):
        setattr(s, key, saved[key])


def test_email_verification_gates_the_api(client, settings) -> None:
    settings.require_email_verification = True
    email, reg = _register(client)
    assert reg["user"]["email_verified"] is False
    h = _h(reg["access_token"])
    assert client.get(f"{API}/auth/me", headers=h).status_code == 200  # allowed while unverified
    blocked = client.get(f"{API}/documents", headers=h)
    assert blocked.status_code == 403 and blocked.json()["error"]["code"] == "EMAIL_NOT_VERIFIED"
    assert client.post(f"{API}/auth/verify-email/send", headers=h).status_code == 202
    token = latest_token(email, "verify_token")
    assert client.post(f"{API}/auth/verify-email/confirm", json={"token": token}).status_code == 200
    again = client.post(f"{API}/auth/verify-email/confirm", json={"token": token})  # single use
    assert again.status_code == 401 and again.json()["error"]["code"] == "INVALID_VERIFICATION_TOKEN"
    assert client.get(f"{API}/documents", headers=h).status_code == 200


def test_password_reset_revokes_every_session(client) -> None:
    email, reg = _register(client)
    old_access, old_refresh = reg["access_token"], reg["refresh_token"]
    unknown = client.post(f"{API}/auth/password/forgot", json={"email": "nobody-here@example.com"})
    known = client.post(f"{API}/auth/password/forgot", json={"email": email})
    assert unknown.status_code == known.status_code == 202 and unknown.json() == known.json()  # no enumeration
    token = latest_token(email, "reset_token")
    weak = client.post(f"{API}/auth/password/reset", json={"token": token, "new_password": "short"})
    assert weak.status_code == 422
    assert client.post(f"{API}/auth/password/reset", json={"token": token, "new_password": "N3wPassw0rdX"}).status_code == 204
    assert client.post(f"{API}/auth/password/reset",
                       json={"token": token, "new_password": "N3wPassw0rdY"}).json()["error"]["code"] == "INVALID_RESET_TOKEN"
    # Whoever held the old tokens (e.g. an attacker who knew the old password) is signed out.
    assert client.get(f"{API}/auth/me", headers=_h(old_access)).json()["error"]["code"] == "TOKEN_REVOKED"
    assert client.post(f"{API}/auth/refresh", json={"refresh_token": old_refresh}).status_code == 401
    assert client.post(f"{API}/auth/login", json={"email": email, "password": PASSWORD}).status_code == 401
    fresh = client.post(f"{API}/auth/login", json={"email": email, "password": "N3wPassw0rdX"})
    assert fresh.status_code == 200 and fresh.json()["user"]["email_verified"] is True  # reset proves the mailbox


def test_admin_created_accounts_must_verify(client, settings) -> None:
    settings.require_email_verification = True
    admin_email, reg = _register(client)
    confirm_latest_verification(client, admin_email)
    member_email = f"invitee-{uuid.uuid4().hex[:6]}@example.com"
    created = client.post(f"{API}/auth/users", headers=_h(reg["access_token"]),
                          json={"email": member_email, "password": PASSWORD})
    assert created.status_code == 201 and created.json()["email_verified"] is False
    login = client.post(f"{API}/auth/login", json={"email": member_email, "password": PASSWORD}).json()
    assert client.get(f"{API}/documents", headers=_h(login["access_token"])).status_code == 403
    confirm_latest_verification(client, member_email)
    assert client.get(f"{API}/documents", headers=_h(login["access_token"])).status_code == 200


def test_only_owner_or_admin_can_delete_or_reprocess(client) -> None:
    _, admin = _register(client, "Owner Corp")
    admin_h = _h(admin["access_token"])
    member_email = f"member-{uuid.uuid4().hex[:6]}@example.com"
    client.post(f"{API}/auth/users", headers=admin_h, json={"email": member_email, "password": PASSWORD})
    member_h = _h(client.post(f"{API}/auth/login", json={"email": member_email, "password": PASSWORD}).json()["access_token"])
    shared = client.post(f"{API}/documents/upload", headers=admin_h,
                         files={"file": ("team.md", (SAMPLES / "team-directory.md").read_bytes())}).json()["document"]["id"]
    # The member can see the shared document but cannot destroy or re-run it.
    assert client.get(f"{API}/documents/{shared}", headers=member_h).status_code == 200
    for response in (client.delete(f"{API}/documents/{shared}", headers=member_h),
                     client.post(f"{API}/documents/{shared}/reprocess", headers=member_h)):
        assert response.status_code == 403 and response.json()["error"]["code"] == "NOT_OWNER"
    own = client.post(f"{API}/documents/upload", headers=member_h,
                      files={"file": ("mine.md", b"# Mine\n\nNeha uses Kafka.")}).json()["document"]["id"]
    assert client.delete(f"{API}/documents/{own}", headers=member_h).status_code == 204
    # Datasets follow the same rule.
    csv = b"name,dept\nA,X\nB,Y\n"
    ds = client.post(f"{API}/datasets/upload", headers=admin_h, files={"file": ("d.csv", csv, "text/csv")}).json()["id"]
    assert client.delete(f"{API}/datasets/{ds}", headers=member_h).json()["error"]["code"] == "NOT_OWNER"
    assert client.delete(f"{API}/datasets/{ds}", headers=admin_h).status_code == 204
    assert client.delete(f"{API}/documents/{shared}", headers=admin_h).status_code == 204


def test_workspace_quotas(client, settings) -> None:
    _, reg = _register(client, "Quota Corp")
    h = _h(reg["access_token"])
    settings.quota_max_documents = 1
    assert client.post(f"{API}/documents/upload", headers=h,
                       files={"file": ("a.md", b"# A\n\nAmit uses Kafka.")}).status_code == 202
    over = client.post(f"{API}/documents/upload", headers=h, files={"file": ("b.md", b"# B\n\nPriya uses Neo4j.")})
    assert over.status_code == 403 and over.json()["error"]["code"] == "QUOTA_EXCEEDED"
    settings.quota_daily_questions = 2
    for _ in range(2):
        assert client.post(f"{API}/chat", headers=h, json={"message": "What does Amit use?"}).status_code == 200
    third = client.post(f"{API}/chat", headers=h, json={"message": "What does Amit use?"})
    assert third.status_code == 403 and third.json()["error"]["code"] == "QUESTION_QUOTA_EXCEEDED"
    usage = client.get(f"{API}/auth/tenant/usage", headers=h).json()
    assert usage["documents"] == {"used": 1, "limit": 1} and usage["questions_today"]["limit"] == 2
