"""Typed client for the FastAPI backend.

All business logic lives in the backend; the Streamlit UI only calls these methods.
Tokens are passed in the Authorization header and refreshed transparently once
when the access token has expired.
"""

from __future__ import annotations

import json
import os
import threading
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

import httpx

DEFAULT_BASE_URL = os.getenv("API_BASE_URL", "http://localhost:8000/api/v1")
# URL of the API as seen from the user's browser (Google sign-in redirects through it).
PUBLIC_API_URL = os.getenv("PUBLIC_API_URL", "http://localhost:8000/api/v1").rstrip("/")


@dataclass
class Tokens:
    """The tokens of one signed-in session, shared by all of its clients.

    A refresh token works only once: using it again ends the session. So a new pair is written into this object, where
    every client finds it, and only one of them fetches it (a download runs in a thread of its own).
    """

    access_token: str
    refresh_token: str
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False, compare=False)


@dataclass(frozen=True)
class PagePicture:
    png: bytes
    page_count: int
    marked: bool  # at least one of the sentences to mark was found on the page


class APIError(Exception):
    def __init__(self, status: int, code: str, message: str, request_id: str | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.request_id = request_id

    def __str__(self) -> str:
        rid = f" (request {self.request_id})" if self.request_id else ""
        return f"{self.message}{rid}"


class APIClient:
    def __init__(
        self,
        base_url: str = DEFAULT_BASE_URL,
        tokens: Tokens | None = None,
        timeout: float = 120.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.tokens = tokens
        self.timeout = timeout

    # ----------------------------------------------------------------- core
    def _access_token(self) -> str | None:
        return self.tokens.access_token if self.tokens else None

    @staticmethod
    def _headers(access_token: str | None) -> dict[str, str]:
        return {"Authorization": f"Bearer {access_token}"} if access_token else {}

    @staticmethod
    def _raise(response: httpx.Response) -> None:
        try:
            body = response.json()
            err = body.get("error", {})
            raise APIError(response.status_code, err.get("code", "HTTP_ERROR"), err.get("message", response.text),
                           body.get("request_id"))
        except (ValueError, AttributeError):
            raise APIError(response.status_code, "HTTP_ERROR", response.text[:300]) from None

    def _send(self, method: str, path: str, *, retry: bool = True, **kwargs: Any) -> httpx.Response:
        token = self._access_token()
        try:
            with httpx.Client(timeout=self.timeout) as client:
                response = client.request(method, f"{self.base_url}{path}", headers=self._headers(token), **kwargs)
        except httpx.HTTPError as exc:
            raise APIError(503, "BACKEND_UNREACHABLE", f"Cannot reach the API: {type(exc).__name__}") from exc
        if response.status_code == 401 and retry and self._try_refresh(token):
            return self._send(method, path, retry=False, **kwargs)
        if response.status_code >= 400:
            self._raise(response)
        return response

    def _request(self, method: str, path: str, *, retry: bool = True, **kwargs: Any) -> Any:
        response = self._send(method, path, retry=retry, **kwargs)
        if response.status_code == 204 or not response.content:
            return None
        return response.json()

    def _try_refresh(self, rejected: str | None) -> bool:
        """Get new tokens after the access token ``rejected`` was turned down."""
        if not self.tokens:
            return False
        with self.tokens.lock:
            if self.tokens.access_token != rejected:
                return True  # another request of this session has done it in the meantime
            try:
                with httpx.Client(timeout=self.timeout) as client:
                    response = client.post(f"{self.base_url}/auth/refresh",
                                           json={"refresh_token": self.tokens.refresh_token})
            except httpx.HTTPError:
                return False
            if response.status_code != 200:
                return False
            data = response.json()
            self.tokens.access_token, self.tokens.refresh_token = data["access_token"], data["refresh_token"]
        return True

    # ----------------------------------------------------------------- auth
    def register(self, email: str, password: str, tenant_name: str, full_name: str | None = None) -> dict[str, Any]:
        data = self._request("POST", "/auth/register", retry=False, json={
            "email": email, "password": password, "tenant_name": tenant_name, "full_name": full_name or None})
        self.tokens = Tokens(data["access_token"], data["refresh_token"])
        return data

    def login(self, email: str, password: str) -> dict[str, Any]:
        data = self._request("POST", "/auth/login", retry=False, json={"email": email, "password": password})
        self.tokens = Tokens(data["access_token"], data["refresh_token"])
        return data

    def auth_providers(self) -> dict[str, bool]:
        return self._request("GET", "/auth/providers", retry=False)

    def demo_status(self) -> dict[str, Any]:
        """Demo workspace state; raises APIError 404 when the backend has the demo turned off."""
        return self._request("GET", "/demo", retry=False)

    def demo_setup(self) -> dict[str, Any]:
        return self._request("POST", "/demo/setup", retry=False)

    def google_exchange(self, code: str) -> dict[str, Any]:
        data = self._request("POST", "/auth/google/exchange", retry=False, json={"code": code})
        self.tokens = Tokens(data["access_token"], data["refresh_token"])
        return data

    def forgot_password(self, email: str) -> dict[str, Any]:
        return self._request("POST", "/auth/password/forgot", retry=False, json={"email": email})

    def reset_password(self, token: str, new_password: str) -> None:
        self._request("POST", "/auth/password/reset", retry=False, json={"token": token, "new_password": new_password})

    def tenant_usage(self) -> dict[str, Any]:
        return self._request("GET", "/auth/tenant/usage")

    def set_sso_domain(self, domain: str | None) -> dict[str, Any]:
        return self._request("PUT", "/auth/tenant/sso-domain", json={"domain": domain})

    def list_users(self) -> list[dict[str, Any]]:
        return self._request("GET", "/auth/users")

    def create_user(self, email: str, password: str, role: str, groups: list[str], full_name: str | None) -> dict[str, Any]:
        return self._request("POST", "/auth/users", json={"email": email, "password": password, "role": role,
                                                          "groups": groups, "full_name": full_name or None})

    def update_user(self, user_id: str, **changes: Any) -> dict[str, Any]:
        return self._request("PATCH", f"/auth/users/{user_id}", json=changes)

    def logout(self) -> None:
        if self.tokens:
            try:
                self._request("POST", "/auth/logout", retry=False, json={"refresh_token": self.tokens.refresh_token})
            finally:
                self.tokens = None

    def me(self) -> dict[str, Any]:
        return self._request("GET", "/auth/me")

    # ------------------------------------------------------------ documents
    def upload_document(self, filename: str, content: bytes, content_type: str | None,
                        access_groups: list[str] | None = None) -> dict[str, Any]:
        files = {"file": (filename, content, content_type or "application/octet-stream")}
        return self._request("POST", "/documents/upload", files=files,
                             data={"access_groups": ",".join(access_groups or [])})

    def set_document_access(self, document_id: str, access_groups: list[str]) -> dict[str, Any]:
        return self._request("PUT", f"/documents/{document_id}/access", json={"access_groups": access_groups})

    def list_documents(self, limit: int = 100, offset: int = 0, status: str | None = None) -> dict[str, Any]:
        params: dict[str, Any] = {"limit": limit, "offset": offset}
        if status:
            params["status"] = status
        return self._request("GET", "/documents", params=params)

    def processed_documents(self, at_most: int = 1000) -> list[dict[str, Any]]:
        """The documents that can be asked about, newest first."""
        found: list[dict[str, Any]] = []
        while len(found) < at_most:
            page = self.list_documents(limit=200, offset=len(found), status="completed")
            found += page["items"]
            if not page["items"] or len(found) >= page["total"]:
                break
        return found

    def document(self, document_id: str) -> dict[str, Any]:
        return self._request("GET", f"/documents/{document_id}")

    def document_status(self, document_id: str) -> dict[str, Any]:
        return self._request("GET", f"/documents/{document_id}/status")

    def delete_document(self, document_id: str) -> None:
        self._request("DELETE", f"/documents/{document_id}")

    def reprocess_document(self, document_id: str) -> dict[str, Any]:
        return self._request("POST", f"/documents/{document_id}/reprocess")

    def document_stats(self) -> dict[str, Any]:
        return self._request("GET", "/documents/stats")

    def document_file(self, document_id: str) -> bytes:
        """The original file, as it was uploaded."""
        return self._send("GET", f"/documents/{document_id}/file").content

    def page_picture(self, document_id: str, page: int, highlight: list[str], width: int = 1400) -> PagePicture:
        """A page of a PDF as a picture, with the given sentences marked."""
        response = self._send("POST", f"/documents/{document_id}/pages/{page}/image",
                              json={"highlight": [text[:1000] for text in highlight[:5]], "width": width})
        return PagePicture(response.content, int(response.headers.get("X-Page-Count", page)),
                           response.headers.get("X-Passage-Marked") == "true")

    def passage(self, document_id: str, chunk_id: str | None = None) -> dict[str, Any]:
        """One passage of a document and the ids of its neighbours; the first one without ``chunk_id``."""
        return self._request("GET", f"/documents/{document_id}/passage", params={"chunk_id": chunk_id} if chunk_id else None)

    # ----------------------------------------------------------------- chat
    @staticmethod
    def _question(message: str, conversation_id: str | None, document_ids: list[str] | None, language: str) -> dict[str, Any]:
        body: dict[str, Any] = {"message": message, "language": language}
        if conversation_id:
            body["conversation_id"] = conversation_id
        if document_ids:
            body["document_ids"] = document_ids
        return body

    def chat(self, message: str, conversation_id: str | None = None, document_ids: list[str] | None = None,
             language: str = "auto") -> dict[str, Any]:
        """Ask a question; ``document_ids`` limits the answer to these documents."""
        return self._request("POST", "/chat", json=self._question(message, conversation_id, document_ids, language))

    def chat_stream(self, message: str, conversation_id: str | None = None, document_ids: list[str] | None = None,
                    language: str = "auto", _retry: bool = True) -> Iterator[dict[str, Any]]:
        """Yield ``{"event": name, "data": dict}`` items parsed from the SSE stream."""
        body, token = self._question(message, conversation_id, document_ids, language), self._access_token()
        try:
            with httpx.Client(timeout=httpx.Timeout(self.timeout, read=None)) as client:
                with client.stream("POST", f"{self.base_url}/chat/stream", json=body, headers=self._headers(token)) as response:
                    if response.status_code == 401 and _retry and self._try_refresh(token):
                        yield from self.chat_stream(message, conversation_id, document_ids, language, _retry=False)
                        return
                    if response.status_code >= 400:
                        response.read()
                        self._raise(response)
                    event, data_lines = "message", []
                    for line in response.iter_lines():
                        if line.startswith(":"):
                            continue  # keep-alive comment
                        if not line:
                            if data_lines:
                                raw = "\n".join(data_lines)
                                try:
                                    payload = json.loads(raw)
                                except ValueError:
                                    payload = {"raw": raw}
                                yield {"event": event, "data": payload}
                            event, data_lines = "message", []
                        elif line.startswith("event:"):
                            event = line[6:].strip()
                        elif line.startswith("data:"):
                            data_lines.append(line[5:].lstrip())
        except httpx.HTTPError as exc:
            raise APIError(503, "BACKEND_UNREACHABLE", f"Streaming connection failed: {type(exc).__name__}") from exc

    def suggested_questions(self, language: str = "en", document_ids: list[str] | None = None, limit: int = 4) -> list[str]:
        """Questions that my documents can answer; empty while there is nothing to ask about."""
        params: dict[str, Any] = {"language": language, "limit": limit}
        if document_ids:
            params["document_ids"] = document_ids
        return self._request("GET", "/chat/suggestions", params=params)["questions"]

    def conversations(self) -> list[dict[str, Any]]:
        return self._request("GET", "/chat/conversations")

    def conversation_messages(self, conversation_id: str) -> list[dict[str, Any]]:
        return self._request("GET", f"/chat/conversations/{conversation_id}/messages")

    def delete_conversation(self, conversation_id: str) -> None:
        self._request("DELETE", f"/chat/conversations/{conversation_id}")

    def export_conversation(self, conversation_id: str, fmt: str = "markdown") -> bytes:
        return self._send("GET", f"/chat/conversations/{conversation_id}/export", params={"format": fmt}).content

    def rate_message(self, message_id: str, rating: int, comment: str | None = None) -> dict[str, Any]:
        return self._request("PUT", f"/chat/messages/{message_id}/feedback", json={"rating": rating, "comment": comment})

    def clear_rating(self, message_id: str) -> None:
        self._request("DELETE", f"/chat/messages/{message_id}/feedback")

    def feedback(self, rating: int | None = None) -> list[dict[str, Any]]:
        return self._request("GET", "/chat/feedback", params={"rating": rating} if rating is not None else None)

    def feedback_evaluation_questions(self) -> dict[str, Any]:
        return self._request("GET", "/chat/feedback/evaluation-questions")

    # ------------------------------------------------------ chat with CSV
    def upload_dataset(self, filename: str, content: bytes, access_groups: list[str] | None = None) -> dict[str, Any]:
        return self._request("POST", "/datasets/upload", files={"file": (filename, content, "text/csv")},
                             data={"access_groups": ",".join(access_groups or [])})

    def datasets(self) -> list[dict[str, Any]]:
        return self._request("GET", "/datasets")

    def dataset(self, dataset_id: str) -> dict[str, Any]:
        return self._request("GET", f"/datasets/{dataset_id}")

    def query_dataset(self, dataset_id: str, question: str, sql: str | None = None) -> dict[str, Any]:
        return self._request("POST", f"/datasets/{dataset_id}/query", json={"question": question, "sql": sql or None})

    def delete_dataset(self, dataset_id: str) -> None:
        self._request("DELETE", f"/datasets/{dataset_id}")

    # --------------------------------------------------------- connectors
    def connectors(self) -> list[dict[str, Any]]:
        return self._request("GET", "/connectors")

    def create_connector(self, name: str, folder_id: str, service_account_json: str, access_groups: list[str],
                         sync_now: bool = True) -> dict[str, Any]:
        return self._request("POST", "/connectors", json={
            "name": name, "folder_id": folder_id, "service_account_json": service_account_json,
            "access_groups": access_groups, "sync_now": sync_now})

    def sync_connector(self, connector_id: str) -> dict[str, Any]:
        return self._request("POST", f"/connectors/{connector_id}/sync")

    def delete_connector(self, connector_id: str, delete_documents: bool = False) -> None:
        self._request("DELETE", f"/connectors/{connector_id}", params={"delete_documents": str(delete_documents).lower()})

    # ------------------------------------------------------- search / graph
    def search(self, query: str, strategy: str = "HYBRID", top_k: int = 8) -> dict[str, Any]:
        return self._request("POST", "/search", json={"query": query, "strategy": strategy, "top_k": top_k})

    def graph_stats(self) -> dict[str, Any]:
        return self._request("GET", "/graph/stats")

    def graph_entities(self, q: str | None = None, types: list[str] | None = None, limit: int = 100) -> list[dict[str, Any]]:
        params: dict[str, Any] = {"limit": limit}
        if q:
            params["q"] = q
        if types:
            params["types"] = types
        return self._request("GET", "/graph/entities", params=params)

    def graph_entity(self, entity_id: str) -> dict[str, Any]:
        return self._request("GET", f"/graph/entities/{entity_id}")

    def graph_subgraph(self, entity_id: str | None = None, types: list[str] | None = None, limit: int = 300,
                       depth: int = 1) -> dict[str, Any]:
        params: dict[str, Any] = {"limit": limit, "depth": depth}
        if entity_id:
            params["entity_id"] = entity_id
        if types:
            params["types"] = types
        return self._request("GET", "/graph/subgraph", params=params)

    def graph_connection(self, source_id: str, target_id: str, max_hops: int = 4) -> dict[str, Any]:
        """The shortest chains of facts between two entities."""
        return self._request("GET", "/graph/path", params={"source_id": source_id, "target_id": target_id,
                                                           "max_hops": max_hops})

    # ------------------------------------------------- graph curation (admin)
    def update_entity(self, entity_id: str, **changes: Any) -> dict[str, Any]:
        return self._request("PATCH", f"/graph/entities/{entity_id}", json=changes)

    def merge_entities(self, keep_id: str, merge_ids: list[str]) -> dict[str, Any]:
        return self._request("POST", "/graph/entities/merge", json={"keep_id": keep_id, "merge_ids": merge_ids})

    def delete_entity(self, entity_id: str) -> None:
        self._request("DELETE", f"/graph/entities/{entity_id}")

    def add_relationship(self, source_id: str, rel_type: str, target_id: str, evidence: str | None) -> dict[str, Any]:
        return self._request("POST", "/graph/relationships", json={"source_id": source_id, "type": rel_type,
                                                                   "target_id": target_id, "evidence": evidence or None})

    def delete_relationship(self, source_id: str, rel_type: str, target_id: str) -> None:
        self._request("POST", "/graph/relationships/delete",
                      json={"source_id": source_id, "type": rel_type, "target_id": target_id})

    def graph_schema(self) -> dict[str, str]:
        return self._request("GET", "/graph/schema")

    # ------------------------------------------------------------ evaluation
    def run_evaluation(self, systems: list[str] | None = None, categories: list[str] | None = None,
                       limit: int | None = None) -> dict[str, Any]:
        body: dict[str, Any] = {}
        if systems:
            body["systems"] = systems
        if categories:
            body["categories"] = categories
        if limit:
            body["limit"] = limit
        return self._request("POST", "/evaluation/run", json=body)

    def evaluation_results(self, run_id: str | None = None) -> dict[str, Any]:
        return self._request("GET", "/evaluation/results", params={"run_id": run_id} if run_id else None)

    def evaluation_dataset(self) -> dict[str, Any]:
        return self._request("GET", "/evaluation/dataset")

    # ------------------------------------------------------- activity (admin)
    def activity(self, category: str | None = None, user_id: str | None = None, since: str | None = None,
                 limit: int = 50, offset: int = 0) -> dict[str, Any]:
        params = {"category": category, "user_id": user_id, "since": since, "limit": limit, "offset": offset}
        return self._request("GET", "/activity", params={k: v for k, v in params.items() if v is not None})

    # --------------------------------------------------------------- system
    def settings(self) -> dict[str, Any]:
        return self._request("GET", "/settings")

    def health(self) -> dict[str, Any]:
        return self._request("GET", "/health/ready", retry=False)
