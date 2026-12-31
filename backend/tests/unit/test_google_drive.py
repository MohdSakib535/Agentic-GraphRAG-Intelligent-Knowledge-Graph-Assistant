"""Google Drive connector: where it sends requests, and how the uploaded key is stored."""

from __future__ import annotations

import json
from urllib.parse import parse_qsl

import httpx
import jwt
import pytest
from google_stub import FOLDER, new_rsa_key

from app.connectors.google_drive import GoogleDriveClient, parse_service_account
from app.core.config import Settings
from app.core.crypto import decrypt, encrypt


@pytest.mark.parametrize("token_uri", [
    "http://169.254.169.254/latest/meta-data/",  # cloud metadata service
    "http://neo4j:7474/",  # another container of the stack
    "https://attacker.example/token",
])
def test_token_uri_of_the_uploaded_key_is_ignored(token_uri: str) -> None:
    private_key, public_key = new_rsa_key()
    settings = Settings()
    sent: list[httpx.Request] = []

    def google(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        if request.method == "POST":
            return httpx.Response(200, json={"access_token": "drive-token", "expires_in": 3600})
        return httpx.Response(200, json={"id": "folder1", "name": "Docs", "mimeType": FOLDER})

    key = parse_service_account(json.dumps({
        "type": "service_account", "client_email": "sync@test.iam.gserviceaccount.com", "private_key": private_key,
        "token_uri": token_uri}))
    client = GoogleDriveClient(settings, key, httpx.MockTransport(google))
    assert client.check_access("folder1")["name"] == "Docs"

    assert [(r.method, r.url.host) for r in sent] == [("POST", "oauth2.googleapis.com"), ("GET", "www.googleapis.com")]
    assertion = dict(parse_qsl(sent[0].content.decode()))["assertion"]
    claims = jwt.decode(assertion, public_key, algorithms=["RS256"], audience=settings.google_token_url)
    assert claims["iss"] == "sync@test.iam.gserviceaccount.com"


@pytest.mark.parametrize("unset", [None, ""])  # docker-compose passes an empty string when ENCRYPTION_KEY is not set
def test_key_file_is_encrypted_without_a_dedicated_encryption_key(unset: str | None) -> None:
    settings = Settings(encryption_key=unset)
    stored = encrypt(settings, "the key file")
    assert "the key file" not in stored
    assert decrypt(settings, stored) == "the key file"
