"""Dashboard: document, graph and conversation metrics + recent activity."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from components import charts, ui
from services.api_client import APIError
from utils.session import handle_api_error

client = ui.page_setup("Dashboard", icon_name="dashboard",
                       subtitle="Documents, knowledge-graph size and recent activity in your workspace.")

try:
    doc_stats = client.document_stats()
    graph_stats = client.graph_stats()
    conversations = client.conversations()
    recent_docs = client.list_documents(limit=10)["items"]
except APIError as exc:
    handle_api_error(exc)
    st.stop()

ui.section("Documents")
processing = doc_stats["processing_documents"] + doc_stats["pending_documents"]
failed = doc_stats["failed_documents"]
row = st.columns(4)
row[0].metric("Total documents", doc_stats["total_documents"], icon=":material/description:", border=True, height="stretch")
row[1].metric("Processed", doc_stats["processed_documents"], icon=":material/check_circle:", border=True, height="stretch")
row[2].metric("Processing", processing, icon=":material/progress_activity:", border=True, height="stretch",
              delta="In progress" if processing else None, delta_color="off", delta_arrow="off")
row[3].metric("Failed", failed, icon=":material/error:", border=True, height="stretch",
              delta="Needs attention" if failed else None, delta_color="inverse", delta_arrow="off")

ui.section("Knowledge graph")
row = st.columns(4)
row[0].metric("Graph entities", graph_stats["entities"], icon=":material/hub:", border=True, height="stretch")
row[1].metric("Relationships", graph_stats["relationships"], icon=":material/share:", border=True, height="stretch")
row[2].metric("Chunks", graph_stats["chunks"], icon=":material/segment:", border=True, height="stretch")
row[3].metric("Conversations", len(conversations), icon=":material/forum:", border=True, height="stretch")

left, right = st.columns(2)
for column, title, key, empty in (
    (left, "Entities by type", "entities_by_type", "Upload documents to build the knowledge graph."),
    (right, "Relationships by type", "relationships_by_type", "Relationships appear once documents are processed."),
):
    with column, st.container(border=True):
        st.markdown(f"**{title}**")
        if graph_stats[key]:
            charts.ranked_bars(graph_stats[key], label="Count", key=f"chart-{key}")
        else:
            ui.empty_state("hub", "Nothing here yet", empty)

ui.section("Recent activity")
activity = [{"when": d["updated_at"], "kind": "Document", "item": d["filename"], "status": ui.status_text(d["status"])}
            for d in recent_docs]
activity += [{"when": c["updated_at"], "kind": "Conversation", "item": c["title"], "status": ""}
             for c in conversations[:10]]
if activity:
    frame = pd.DataFrame(sorted(activity, key=lambda a: a["when"], reverse=True)[:15])
    frame["when"] = pd.to_datetime(frame["when"], utc=True).dt.tz_localize(None)
    frame = frame.rename(columns={"when": "When (UTC)", "kind": "Type", "item": "Item", "status": "Status"})
    st.dataframe(
        frame.style.map(ui.status_cell_style, subset=["Status"]), hide_index=True, width="stretch",
        column_config={"When (UTC)": st.column_config.DatetimeColumn(format="YYYY-MM-DD HH:mm", width="small"),
                       "Type": st.column_config.TextColumn(width="small"),
                       "Item": st.column_config.TextColumn(width="large"),
                       "Status": st.column_config.TextColumn(width="small")})
else:
    ui.empty_state("history", "No activity yet", "Uploaded documents and conversations will show up here.")
