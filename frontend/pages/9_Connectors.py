"""Content connectors (admin): keep a Google Drive folder in sync with the knowledge base."""

from __future__ import annotations

from functools import partial

import streamlit as st

from components import ui
from services.api_client import APIError
from utils.session import handle_api_error, parse_groups

client = ui.page_setup("Connectors", icon_name="cable", admin=True,
                       subtitle="Keep a Google Drive folder in sync with your knowledge base.")

with st.expander("How Google Drive sync works", icon=":material/help:"):
    st.markdown(
        "1. Share a folder with a Google Cloud service account (**Viewer** access).\n"
        "2. Paste the service-account JSON key below. It is stored encrypted and never shown again.\n"
        "3. PDFs, Word, text and Markdown files, and Google Docs, in the folder and its subfolders are ingested.\n"
        "4. Syncs are incremental: changed files are re-processed, and files removed from Drive are removed from "
        "the knowledge base.")

try:
    connectors = client.connectors()
except APIError as exc:
    handle_api_error(exc)
    connectors = []


def sync_chips(stats: dict) -> list[str]:
    """What the last sync did, as chips (a failure is flagged with an icon and a word, not only a colour)."""
    failed, skipped = len(stats.get("failed") or []), len(stats.get("skipped") or [])
    items = [ui.chip(f"{stats.get('created', 0)} added", "ok", "add_circle"),
             ui.chip(f"{stats.get('updated', 0)} updated", "info", "sync"),
             ui.chip(f"{stats.get('unchanged', 0)} unchanged", "neutral", "drag_handle"),
             ui.chip(f"{stats.get('removed', 0)} removed", "neutral", "remove_circle")]
    if skipped:
        items.append(ui.chip(f"{skipped} skipped", "warn", "skip_next"))
    if failed:
        items.append(ui.chip(f"{failed} failed", "bad", "error"))
    return items


if not connectors:
    ui.empty_state("cable", "No connectors yet", "Connect a Google Drive folder below to start syncing documents.")

for c in connectors:
    with st.container(border=True):
        top = st.columns([5, 1.3, 1.3], vertical_alignment="center")
        with top[0]:
            folder = c["config"].get("folder_name") or c["config"].get("folder_id")
            st.markdown(f"**{c['name']}**")
            ui.chips([ui.status_chip(c["status"]), ui.chip(f"Drive folder · {folder}", "neutral", "folder", text_only=True)])
        if top[1].button("Sync now", key=f"sync-{c['id']}", icon=":material/sync:", width="stretch"):
            try:
                client.sync_connector(c["id"])
            except APIError as exc:
                handle_api_error(exc)
            else:
                st.toast("Sync started.")
                st.rerun()
        if top[2].button("Remove", key=f"ask-remove-{c['id']}", icon=":material/delete:", width="stretch"):
            ui.confirm_dialog(
                "Remove connector", c["name"],
                "Syncing stops. Documents it already brought in stay unless you tick the box below.",
                partial(client.delete_connector, c["id"]), icon_name="cable", confirm_label="Remove connector",
                option="Also delete its documents", done="Connector removed.")
        st.caption(f"Service account: `{c['config'].get('service_account')}` · "  # code style: no e-mail autolink
                   f"Groups: {', '.join(c['access_groups']) or 'whole workspace'}")
        if c.get("last_sync_at"):
            ui.chips(sync_chips(c.get("last_sync_stats") or {}),
                     label=f"Last sync {c['last_sync_at'][:19].replace('T', ' ')} UTC")
        else:
            st.caption("Not synced yet.")
        if c.get("last_error"):
            st.error(c["last_error"])

ui.section("Connect a Google Drive folder")
with st.container(border=True), st.form("new-connector", clear_on_submit=True, border=False):
    name = st.text_input("Name", placeholder="Engineering wiki")
    folder = st.text_input("Folder ID", help="The last part of the folder URL: drive.google.com/drive/folders/<ID>")
    key = st.text_area("Service-account JSON key", height=160, placeholder='{"type": "service_account", ...}')
    groups = st.text_input("Restrict synced documents to groups (optional)")
    sync_now = st.checkbox("Start the first sync now", value=True)
    if st.form_submit_button("Connect", type="primary", icon=":material/cable:"):
        folder_id = folder.strip().rstrip("/").split("/")[-1].split("?")[0]
        try:
            client.create_connector(name.strip() or "Google Drive", folder_id, key.strip(), parse_groups(groups), sync_now)
        except APIError as exc:
            handle_api_error(exc)
        else:
            st.toast("Connected. The folder will appear below.")
            st.rerun()
