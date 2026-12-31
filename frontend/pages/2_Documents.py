"""Documents: upload, list, ingestion progress, metadata and deletion."""

from __future__ import annotations

import hashlib
import time
from functools import partial

import pandas as pd
import streamlit as st

from components import ui
from components.source_viewer import Source, download_button, open_source
from services.api_client import APIError
from utils.session import can_modify, handle_api_error, is_admin, parse_groups

client = ui.page_setup("Documents", icon_name="description",
                       subtitle="Upload files, watch them become a knowledge graph, and control who can see them.")

PIPELINE = [
    ("QUEUED", "Queued"), ("PARSING", "Parsing"), ("CLEANING", "Cleaning"), ("CHUNKING", "Chunking"),
    ("EXTRACTING_ENTITIES", "Entity extraction"), ("EXTRACTING_RELATIONSHIPS", "Relationship extraction"),
    ("RESOLVING_ENTITIES", "Entity resolution"), ("BUILDING_GRAPH", "Graph construction"), ("EMBEDDING", "Embedding"),
    ("INDEXING", "Vector indexing"), ("COMPLETED", "Completed"),
]
STAGES = [s for s, _ in PIPELINE]
STAGE_LABELS = dict(PIPELINE)
STATUS_FILTERS = {"All": None, "Completed": "completed", "Processing": "processing", "Pending": "pending",
                  "Failed": "failed"}


def render_pipeline(job: dict | None) -> None:
    if not job:
        st.caption("No ingestion job.")
        return
    stage, status = job.get("stage"), job.get("status")
    failed, completed = status == "FAILED", status == "COMPLETED"
    current = STAGES.index(stage) if stage in STAGES else (len(STAGES) - 1 if completed else 0)
    progress = int(job.get("progress") or 0)
    st.progress(progress / 100, text=f"{str(status).title()} · {STAGE_LABELS.get(stage, stage)} · {progress}%")
    st.html(ui.pipeline_html(PIPELINE, current=current, failed=failed, completed=completed))
    if failed:
        st.error(f"{job.get('error_code')}: {job.get('error_message')}")


# ------------------------------------------------------------------ upload
with st.container(border=True):
    st.markdown("**Upload documents**")
    left, right = st.columns([3, 2], gap="large")
    with left:
        uploads = st.file_uploader("Files to upload", type=["pdf", "docx", "txt", "md"], accept_multiple_files=True,
                                   label_visibility="collapsed",
                                   key=f"doc-upload-{st.session_state.get('upload_round', 0)}")  # new key = empty picker
        st.caption("PDF (scanned pages are OCR'd), Word, text or Markdown. Spreadsheets are analysed on the "
                   "**Chat with CSV** page.")
    with right:
        my_groups = (st.session_state.get("user") or {}).get("groups") or []
        groups_text = st.text_input(
            "Restrict to groups (optional)", placeholder="engineering, hr",
            help="Empty = visible to everyone in the workspace. Otherwise only members of these groups (and admins) "
                 "can see the document, its chunks and the graph facts it supports."
                 + ("" if is_admin() else f" You can use your groups: {', '.join(my_groups) or 'none'}."))
        upload_clicked = st.button("Upload and process", type="primary", icon=":material/upload:",
                                   disabled=not uploads, width="stretch")
if upload_clicked and uploads:
    queued = 0
    for up in uploads:
        try:
            res = client.upload_document(up.name, up.getvalue(), up.type, parse_groups(groups_text))
        except APIError as exc:
            if exc.status == 401:
                handle_api_error(exc)
            st.error(f"{up.name}: {exc}")
        else:
            queued += 1
            st.session_state["watch_document"] = res["document"]["id"]
            st.session_state["watch_name"] = up.name
    if queued == len(uploads):  # everything went through: empty the picker so the same files are not sent twice
        st.session_state["upload_round"] = st.session_state.get("upload_round", 0) + 1
        st.toast(f"Queued {queued} document{'s' if queued != 1 else ''} for processing.")
        st.rerun()

watch = st.session_state.get("watch_document")
if watch:
    try:
        status = client.document_status(watch)
    except APIError:
        status = None
        st.session_state.pop("watch_document", None)
    if status:
        with st.container(border=True):
            st.markdown(f"**Ingestion progress** · {ui.esc(st.session_state.get('watch_name') or 'document')}")
            render_pipeline(status.get("job"))
            if status["status"] in ("PENDING", "PROCESSING"):
                time.sleep(1.5)
                st.rerun()
            elif st.button("Dismiss", type="tertiary", icon=":material/close:"):
                st.session_state.pop("watch_document", None)
                st.rerun()

# -------------------------------------------------------------------- list
ui.section("Your documents")
choice = st.segmented_control("Status", list(STATUS_FILTERS), default="All", label_visibility="collapsed",
                              key="doc-status-filter") or "All"
try:
    docs = client.list_documents(limit=200, status=STATUS_FILTERS[choice])
except APIError as exc:
    handle_api_error(exc)
    st.stop()

items = docs["items"]
if not items:
    ui.empty_state("description", "No documents yet" if choice == "All" else f"No {choice.lower()} documents",
                   "Upload a file above to get started." if choice == "All" else "Try a different status filter.")
    st.stop()

table = pd.DataFrame([{
    "Document": d["filename"], "Status": ui.status_text(d["status"]),
    "Pages": "–" if d["page_count"] is None else str(d["page_count"]),  # only PDFs have pages
    "Chunks": d["chunk_count"], "Entities": d["entity_count"],
    "Relationships": d["relationship_count"], "Access": ", ".join(d.get("access_groups") or []) or "Everyone",
    "Uploaded (UTC)": pd.to_datetime(d["created_at"], utc=True).tz_localize(None),
} for d in items])
# A table selection is a row *number*. After an upload, a delete or a filter change the same number would point at a
# different document, so the widget is keyed by the ids on show: when they change the selection starts over.
shown = hashlib.sha1("|".join(d["id"] for d in items).encode(), usedforsecurity=False).hexdigest()[:10]
event = st.dataframe(
    table.style.map(ui.status_cell_style, subset=["Status"]),
    hide_index=True, width="stretch", on_select="rerun", selection_mode="single-row", key=f"docs-table-{shown}",
    column_config={  # pixel widths so the whole table fits next to the sidebar
        "Document": st.column_config.TextColumn(width=250),
        "Status": st.column_config.TextColumn(width=118),
        "Pages": st.column_config.TextColumn(width=62),
        "Chunks": st.column_config.NumberColumn(format="%d", width=70),
        "Entities": st.column_config.NumberColumn(format="%d", width=76),
        "Relationships": st.column_config.NumberColumn(format="%d", width=108),
        "Access": st.column_config.TextColumn(width=100),
        "Uploaded (UTC)": st.column_config.DatetimeColumn(format="YYYY-MM-DD HH:mm", width=140),
    })
selected_rows = event.selection.rows if event and event.selection else []
doc = items[selected_rows[0]] if selected_rows and selected_rows[0] < len(items) else items[0]
st.caption(f"{len(items)} document{'s' if len(items) != 1 else ''}. Click a row to manage that document "
           "(until you pick one, the newest is shown below).")

# ------------------------------------------------------------------ detail
try:
    detail = client.document(doc["id"])
except APIError as exc:
    handle_api_error(exc)
    st.stop()
allowed = can_modify(doc.get("uploaded_by"), managed=doc.get("connector_id") is not None)

with st.container(border=True):
    st.markdown(f"#### {ui.md(doc['title'] or doc['filename'])}")
    ui.chips([
        ui.status_chip(doc["status"]),
        ui.chip(doc["file_type"].upper(), "neutral", "draft"),
        ui.chip(", ".join(doc.get("access_groups") or []) or "Everyone in the workspace", "neutral",
                "lock" if doc.get("access_groups") else "public", text_only=True),
        ui.chip("Synced from Google Drive", "info", "cloud_sync") if doc.get("connector_id") else "",
    ])
    st.caption(f"File: {ui.md(doc['filename'])}")
    is_pdf = doc["file_type"] == "pdf"
    with st.container(horizontal=True, gap="small"):
        if st.button("View", icon=":material/visibility:", type="primary", key=f"view-{doc['id']}",
                     disabled=not is_pdf and doc["status"] != "COMPLETED",  # other files are shown as they were indexed
                     help="Look at the document here"):
            open_source(Source(document_id=doc["id"], filename=doc["filename"], page=1 if is_pdf else None))
        download_button(doc["id"], doc["filename"], key=f"download-{doc['id']}")
        if st.button("Reprocess", icon=":material/refresh:", disabled=not allowed,
                     help="Run the ingestion pipeline again. Manual graph edits are kept."):
            try:
                client.reprocess_document(doc["id"])
                st.session_state["watch_document"] = doc["id"]
                st.session_state["watch_name"] = doc["filename"]
                st.rerun()
            except APIError as exc:
                st.error(str(exc))
        if st.button("Delete", icon=":material/delete:", disabled=not allowed, key=f"ask-delete-{doc['id']}"):
            ui.confirm_dialog(
                "Delete document", doc["filename"],
                "Its chunks, graph facts and stored file are deleted too. This cannot be undone.",
                partial(client.delete_document, doc["id"]), icon_name="description", done="Document deleted.")
    if not allowed:
        st.caption("Only the uploader or a workspace admin can reprocess or delete this document"
                   + (" (it is managed by a connector)." if doc.get("connector_id") else "."))

    stats = st.columns(4)
    stats[0].metric("Pages", detail["page_count"] if detail["page_count"] is not None else "n/a")
    stats[1].metric("Chunks", detail["chunk_count"])
    stats[2].metric("Entities", detail["entity_count"])
    stats[3].metric("Relationships", detail["relationship_count"])

    tab_names = ["Ingestion", "Metadata"] + (["Access"] if is_admin() else [])
    tabs = st.tabs(tab_names)
    with tabs[0]:
        render_pipeline(detail.get("latest_job"))
        if detail.get("latest_job") and detail["latest_job"].get("stats"):
            with st.expander("Job statistics"):
                st.json(detail["latest_job"]["stats"], expanded=False)
    with tabs[1]:
        st.json({k: detail[k] for k in ("id", "filename", "file_type", "size_bytes", "checksum", "status",
                                        "page_count", "chunk_count", "entity_count", "relationship_count")}
                | {"metadata": detail["metadata"]}, expanded=False)
    if is_admin():
        with tabs[2], st.form(f"access-{doc['id']}", border=False):
            new_groups = st.text_input("Access groups for this document (empty = everyone)",
                                       ", ".join(doc.get("access_groups") or []))
            if st.form_submit_button("Update access", type="primary"):
                try:
                    client.set_document_access(doc["id"], parse_groups(new_groups))
                except APIError as exc:
                    handle_api_error(exc)
                else:
                    st.toast("Access updated. It applies immediately to search, the graph and chat.")
                    st.rerun()
