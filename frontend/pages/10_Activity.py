"""Activity log: who signed in, uploaded, changed or deleted something, and when (admins only)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pandas as pd
import streamlit as st

from components import ui
from services.api_client import APIError
from utils.session import handle_api_error

client = ui.page_setup("Activity", icon_name="history", admin=True,
                       subtitle="Who signed in, uploaded, changed or deleted something in this workspace. Questions and "
                                "answers are private to the person who asked and are not listed here.")

KINDS = {
    "all": "Everything", "account": "Accounts", "documents": "Documents", "datasets": "CSV files",
    "connectors": "Connectors", "graph": "Graph edits", "feedback": "Ratings",
}
PERIODS = {"All time": None, "Last 24 hours": 1, "Last 7 days": 7, "Last 30 days": 30}
ROWS = 50
# Shown in a column of their own, or of no use to a reader.
SKIPPED = {"filename", "name", "domain", "rating", "target_id", "merged", "folder_id"}


def details_text(details: dict[str, Any]) -> str:
    """``{"access_groups": ["hr"]}`` -> ``access groups: hr``"""
    parts = []
    for key, value in details.items():
        if key in SKIPPED or value is None:
            continue
        if key == "size":
            text = f"{value / 1024:,.0f} KB" if value >= 1024 else f"{value} bytes"
        elif key == "access_groups":
            text = ", ".join(value) or "everyone"
        elif isinstance(value, bool):
            text = "yes" if value else "no"
        elif isinstance(value, list):
            text = ", ".join(map(str, value)) or "none"
        else:
            text = str(value)
        parts.append(f"{key.removeprefix('is_').replace('_', ' ')}: {text}")
    return " · ".join(parts)


def warning_style(value: object) -> str:
    return f"color:{ui.palette()['bad-fg']};font-weight:600" if str(value).startswith("⚠") else ""


try:
    people = {u["id"]: u["email"] for u in client.list_users()}
except APIError as exc:
    handle_api_error(exc)
    people = {}

kind = st.pills("Kind", list(KINDS), default="all", required=True, format_func=lambda key: KINDS[key], key="activity-kind",
                label_visibility="collapsed")
person_column, period_column = st.columns(2)
person = person_column.selectbox("Who", ["all", *people], format_func=lambda i: people.get(i, "Everyone"), key="activity-person")
period = period_column.selectbox("When", list(PERIODS), key="activity-period")

if st.session_state.get("activity-filters") != (kind, person, period):  # another list: begin with its newest entries
    st.session_state["activity-filters"] = (kind, person, period)
    st.session_state["activity-offset"] = 0
offset = st.session_state["activity-offset"]
days = PERIODS[period]
try:
    log = client.activity(category=None if kind == "all" else kind, user_id=None if person == "all" else person,
                          since=(datetime.now(UTC) - timedelta(days=days)).isoformat() if days else None,
                          limit=ROWS, offset=offset)
except APIError as exc:
    handle_api_error(exc)
    st.stop()

entries = log["items"]
if not entries:
    ui.empty_state("history", "Nothing here", "No activity matches this choice.")
    st.stop()

table = pd.DataFrame([{
    "When": pd.to_datetime(e["created_at"], utc=True).tz_localize(None),
    "Who": (e["user"]["full_name"] or e["user"]["email"]) if e["user"] else "–",
    "What": f"⚠ {e['label']}" if e["warning"] else e["label"],
    "About": e["subject"] or "",
    "Details": details_text(e["details"]),
} for e in entries])
st.dataframe(
    table.style.map(warning_style, subset=["What"]), hide_index=True, width="stretch",
    height=min(38 + 35 * len(entries), 640),
    column_config={
        "When": st.column_config.DatetimeColumn("When (UTC)", format="YYYY-MM-DD HH:mm:ss", width=155),
        "Who": st.column_config.TextColumn(width=130),
        "What": st.column_config.TextColumn(width=200),
        "About": st.column_config.TextColumn(width=185),
        "Details": st.column_config.TextColumn(width=145),
    })


def turn(by: int) -> None:
    st.session_state["activity-offset"] = max(0, offset + by)


with st.container(horizontal=True, vertical_alignment="center"):
    st.caption(f"{offset + 1:,}–{offset + len(entries):,} of {log['total']:,}, newest first", width="content")
    st.space("stretch")
    st.button("Newer", icon=":material/chevron_left:", disabled=offset == 0, on_click=turn, args=(-ROWS,))
    st.button("Older", icon=":material/chevron_right:", icon_position="right", on_click=turn, args=(ROWS,),
              disabled=offset + len(entries) >= log["total"])
