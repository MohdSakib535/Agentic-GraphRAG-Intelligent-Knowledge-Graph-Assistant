"""Authentication/session helpers backed by ``st.session_state``.

Tokens live only in server-side Streamlit session state (never in URLs, query
params or browser storage) and are cleared on logout.
"""

from __future__ import annotations

import contextlib
from typing import Any

import streamlit as st

from services.api_client import APIClient, APIError

_AUTH_KEYS = ("tokens", "user", "tenant")
_CHAT_KEYS = ("conversation_id", "messages", "chat_documents", "chat_language")


def get_client() -> APIClient:
    return APIClient(tokens=st.session_state.get("tokens"))


def is_authenticated() -> bool:
    return st.session_state.get("tokens") is not None


def set_session(client: APIClient, auth_response: dict[str, Any]) -> None:
    st.session_state["tokens"] = client.tokens
    st.session_state["user"] = auth_response.get("user")
    try:
        st.session_state["tenant"] = client.me().get("tenant")
    except APIError:
        st.session_state["tenant"] = None


def clear_session() -> None:
    for key in (*_AUTH_KEYS, *_CHAT_KEYS):
        st.session_state.pop(key, None)


def logout() -> None:
    with contextlib.suppress(APIError):  # the local session is cleared regardless
        get_client().logout()
    clear_session()


def has_ai_model() -> bool:
    """``False`` when the server answers without an AI model (offline mode). Asked once per session."""
    if "ai_provider" not in st.session_state:
        try:
            st.session_state["ai_provider"] = get_client().settings().get("llm_provider")
        except APIError:
            return True
    return st.session_state["ai_provider"] != "heuristic"


def current_user_id() -> str | None:
    return (st.session_state.get("user") or {}).get("id")


def can_modify(owner_id: str | None, managed: bool = False) -> bool:
    """Mirrors the API rule: the uploader or an admin; connector-managed items are admin-only."""
    return is_admin() or (not managed and owner_id is not None and owner_id == current_user_id())


def is_admin() -> bool:
    return (st.session_state.get("user") or {}).get("role") == "admin"


def require_admin() -> APIClient:
    client = require_auth()
    if not is_admin():
        st.error("This page is available to workspace administrators only.")
        st.stop()
    return client


def parse_groups(text: str) -> list[str]:
    return sorted({g.strip().lower() for g in text.replace(";", ",").split(",") if g.strip()})


def require_auth() -> APIClient:
    """Stop rendering the page unless the user is logged in."""
    if not is_authenticated():
        st.warning("Please log in to continue.")
        if st.button("Go to login"):
            st.rerun()
        st.stop()
    return get_client()


def handle_api_error(exc: APIError) -> None:
    if exc.status == 401:
        clear_session()
        st.error("Your session expired. Please log in again.")
        if st.button("Log in again"):
            st.rerun()
        st.stop()
    elif exc.status == 429:
        st.warning(f"Rate limit reached: {exc.message}")
    else:
        st.error(f"{exc.code}: {exc}")
