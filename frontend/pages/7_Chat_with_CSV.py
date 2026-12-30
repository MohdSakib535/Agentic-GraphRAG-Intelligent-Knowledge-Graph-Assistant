"""Chat with CSV: upload a table and ask analytical questions answered by validated, sandboxed SQL."""

from __future__ import annotations

from functools import partial
from typing import Any

import pandas as pd
import streamlit as st

from components import charts, ui
from components.chat import chat_message
from services.api_client import APIError
from utils.session import can_modify, handle_api_error, parse_groups

client = ui.page_setup(
    "Chat with CSV", icon_name="table_chart", narrow=True,
    subtitle="Upload a CSV and ask in plain English. Each question becomes one read-only SQL query, validated and "
             "run in a sandbox, so totals, averages and rankings are exact. You can review and edit the SQL.")

# ------------------------------------------------------------------ upload
with st.expander("Upload a dataset", icon=":material/upload_file:"):
    with st.form("dataset-upload", clear_on_submit=True, border=False):
        file = st.file_uploader("CSV or TSV file with a header row", type=["csv", "tsv"])
        groups_text = st.text_input("Restrict to groups (optional, comma-separated)",
                                    help="Empty = everyone in the workspace can query it.")
        submitted = st.form_submit_button("Upload", type="primary", icon=":material/upload:")
    if submitted and file is not None:
        try:
            created = client.upload_dataset(file.name, file.getvalue(), parse_groups(groups_text))
        except APIError as exc:
            handle_api_error(exc)
        else:
            st.session_state["dataset_id"] = created["id"]
            st.session_state.pop("csv_history", None)
            st.success(f"Uploaded **{created['name']}**: {created['row_count']:,} rows, {len(created['columns'])} columns.")

try:
    datasets = client.datasets()
except APIError as exc:
    handle_api_error(exc)
    st.stop()

if not datasets:
    ui.empty_state("table_chart", "No datasets yet",
                   "Open “Upload a dataset” above and add a CSV. A sample lives at backend/data/datasets/employees.csv.")
    st.stop()

by_id = {d["id"]: d for d in datasets}
default = st.session_state.get("dataset_id")
pick_col, tools_col = st.columns([4, 1], vertical_alignment="bottom")
with pick_col:
    selected = st.selectbox("Dataset", list(by_id), index=list(by_id).index(default) if default in by_id else 0,
                            format_func=lambda i: f"{by_id[i]['name']} · {by_id[i]['row_count']:,} rows")
if selected != st.session_state.get("dataset_id"):
    st.session_state["dataset_id"] = selected
    st.session_state["csv_history"] = []


@st.cache_data(ttl=60, show_spinner=False)
def _detail(dataset_id: str, _token: str) -> dict[str, Any]:
    return client.dataset(dataset_id)


try:
    detail = _detail(selected, client.tokens.access_token[-12:] if client.tokens else "")
except APIError as exc:
    handle_api_error(exc)
    st.stop()

def delete_dataset(dataset_id: str) -> None:
    client.delete_dataset(dataset_id)
    st.session_state.pop("dataset_id", None)
    _detail.clear()


with tools_col:
    if can_modify(by_id[selected].get("uploaded_by")) and st.button(  # uploader or admin
            "Delete", icon=":material/delete:", width="stretch", key="ask-delete-dataset"):
        ui.confirm_dialog("Delete dataset", by_id[selected]["name"],
                          "The dataset and all of its rows are deleted. This cannot be undone.",
                          partial(delete_dataset, selected), icon_name="table_chart", done="Dataset deleted.")

with st.expander(f"Columns and preview · {len(detail['columns'])} columns", icon=":material/table_view:"):
    schema_tab, preview_tab = st.tabs(["Columns", "Preview"])
    with schema_tab:
        rows = []
        for c in detail["columns"]:
            summary = ""
            if c["kind"] in {"number", "date"}:
                summary = f"{c.get('min')} … {c.get('max')}"
            elif c.get("top_values"):
                summary = ", ".join(c["top_values"][:6])
            rows.append({"column": c["name"], "original": c["original_name"], "type": c["kind"],
                         "distinct": c["distinct"], "nulls": c["nulls"], "values / range": summary})
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    with preview_tab:
        st.dataframe(pd.DataFrame(detail["preview_rows"], columns=detail["preview_columns"]), hide_index=True,
                     width="stretch")


def suggestions_for(columns: list[dict[str, Any]], row_count: int) -> list[str]:
    """Starter questions built from this table's own columns (so they make sense for any dataset)."""
    def word(col: dict[str, Any]) -> str:
        return str(col.get("original_name") or col["name"]).lower()

    # a column worth grouping by repeats values (not an id or a name that is different on every row)
    groups = sorted((c for c in columns if c["kind"] == "text" and 2 <= c["distinct"] <= min(30, row_count // 2)),
                    key=lambda c: c["distinct"])
    numbers = [c for c in columns if c["kind"] == "number"]
    dates = [c for c in columns if c["kind"] == "date"]
    ideas: list[str] = []
    if groups:
        ideas.append(f"How many rows per {word(groups[0])}?")
    if groups and numbers:
        ideas.append(f"What is the average {word(numbers[0])} by {word(groups[0])}?")
    if numbers:
        ideas.append(f"Show the top 5 rows by {word(numbers[0])}")
    if dates:
        ideas.append("How many rows per year?")
    return ideas or ["How many rows are there?"]


def render_result(result: dict[str, Any], key: str) -> None:
    st.markdown(result["answer"])
    frame = pd.DataFrame(result["rows"], columns=result["columns"])
    chart = result.get("chart")
    if chart and not frame.empty and chart["x"] in frame and chart["y"] in frame:
        data = frame.set_index(chart["x"])[[chart["y"]]]
        if chart["type"] == "line":
            st.line_chart(data, color=charts.accent(), height=260)
        else:
            st.bar_chart(data, color=charts.accent(), height=260)
    if not frame.empty:
        st.dataframe(frame, hide_index=True, width="stretch")
        st.download_button("Download result (CSV)", frame.to_csv(index=False).encode(), file_name="result.csv",
                           mime="text/csv", key=f"dl-{key}", icon=":material/download:")
    if result.get("truncated"):
        st.caption(f"Showing the first {len(result['rows'])} rows.")
    with st.expander(f"SQL · {result['planner']} planner · {result['latency_ms']} ms", icon=":material/code:"):
        st.code(result["sql"], language="sql")
        st.caption(result.get("explanation") or "")
        edited = st.text_area("Edit and re-run (single SELECT over table `data`)", result["sql"], key=f"sql-{key}",
                              height=120)
        if st.button("Run edited SQL", key=f"run-{key}", icon=":material/play_arrow:"):
            st.session_state["pending_sql"] = (result["question"], edited)
            st.rerun()


history: list[dict[str, Any]] = st.session_state.setdefault("csv_history", [])
pending = st.session_state.pop("pending_sql", None)
queued = st.session_state.pop("queued_question", None)  # set by a suggestion click on the previous run
question = st.chat_input("Ask a question about this dataset…", max_chars=2000) or queued

if not history and not (question or pending):
    ui.label("Try asking")
    if picked := ui.suggestions(suggestions_for(detail["columns"], int(by_id[selected]["row_count"])), key="csv-try",
                                align="left"):
        st.session_state["queued_question"] = picked
        st.rerun()

for i, item in enumerate(history):
    with chat_message("user"):
        st.markdown(item["question"])
    with chat_message("assistant"):
        render_result(item, str(i))

if question or pending:
    q, sql = (question, None) if question else pending
    with chat_message("user"):
        st.markdown(q if not sql else f"{q}\n\n_(edited SQL)_")
    with chat_message("assistant"):
        try:
            with st.spinner("Planning and running the query…"):
                result = client.query_dataset(selected, q, sql)
        except APIError as exc:
            if exc.code in {"QUESTION_NOT_UNDERSTOOD", "SQL_REJECTED"}:
                st.warning(exc.message)
            else:
                handle_api_error(exc)
        else:
            history.append(result)
            render_result(result, str(len(history) - 1))
