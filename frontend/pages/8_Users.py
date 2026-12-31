"""Workspace administration: users, roles, access groups and answer feedback."""

from __future__ import annotations

import json

import pandas as pd
import streamlit as st

from components import ui
from services.api_client import APIError
from utils.session import handle_api_error, parse_groups

client = ui.page_setup(
    "Users & groups", icon_name="group", admin=True,
    subtitle="Groups control who can see restricted documents: a document limited to groups is visible only to "
             "members of at least one of them. Admins see everything, and unrestricted documents are visible to all.")

users_tab, feedback_tab = st.tabs([":material/group: Users", ":material/rate_review: Answer feedback"])

with users_tab:
    try:
        users = client.list_users()
    except APIError as exc:
        handle_api_error(exc)
        users = []
    me = (st.session_state.get("user") or {}).get("id")
    if users:
        table = pd.DataFrame([{
            "email": u["email"], "name": u.get("full_name") or "", "role": u["role"].title(),
            "groups": ", ".join(u.get("groups") or []), "sign-in": u.get("auth_provider", "password").title(),
            "status": ui.status_text("ACTIVE" if u["is_active"] else "INACTIVE"),
        } for u in users])
        st.dataframe(
            table.style.map(ui.status_cell_style, subset=["status"]), hide_index=True, width="stretch",
            column_config={"email": "Email", "name": "Name", "role": "Role", "groups": "Groups", "sign-in": "Sign-in",
                           "status": "Status"})

    edit_col, add_col = st.columns(2, gap="medium")
    with edit_col, st.container(border=True):
        st.markdown("**Edit a user**")
        if users:
            by_id = {u["id"]: u for u in users}
            uid = st.selectbox("User", list(by_id), format_func=lambda i: by_id[i]["email"])
            target = by_id[uid]
            with st.form(f"edit-{uid}", border=False):
                role = st.selectbox("Role", ["member", "admin"], index=0 if target["role"] == "member" else 1,
                                    disabled=uid == me)
                groups = st.text_input("Groups (comma-separated)", ", ".join(target.get("groups") or []))
                active = st.checkbox("Active", value=target["is_active"], disabled=uid == me,
                                     help="Deactivating signs the user out everywhere.")
                if st.form_submit_button("Save", type="primary", icon=":material/save:"):
                    changes = {"groups": parse_groups(groups)}
                    if uid != me:
                        changes.update(role=role, is_active=active)
                    try:
                        client.update_user(uid, **changes)
                    except APIError as exc:
                        handle_api_error(exc)
                    else:
                        st.toast("User saved.")
                        st.rerun()
        else:
            st.caption("No users to edit yet.")

    with add_col, st.container(border=True):
        st.markdown("**Add a user**")
        with st.form("create-user", clear_on_submit=True, border=False):
            email = st.text_input("Email")
            full_name = st.text_input("Full name")
            password = st.text_input("Initial password", type="password",
                                     help="At least 8 characters with upper- and lower-case letters and a digit.")
            role = st.selectbox("Role", ["member", "admin"])
            groups = st.text_input("Groups (comma-separated)", placeholder="engineering, hr")
            if st.form_submit_button("Create user", type="primary", icon=":material/person_add:"):
                try:
                    client.create_user(email.strip(), password, role, parse_groups(groups), full_name.strip())
                except APIError as exc:
                    handle_api_error(exc)
                else:
                    st.toast(f"Created user `{email.strip()}`.")  # a toast survives the rerun; st.success would not
                    st.rerun()

    with st.expander("Google Workspace domain", icon=":material/domain:"):
        tenant = st.session_state.get("tenant") or {}
        current = tenant.get("sso_domain")
        st.caption("Colleagues who sign in with Google from a claimed domain join this workspace as members. "
                   "To claim a domain you must have signed in with a Google Workspace account of that domain.")
        st.write(f"Current domain: **{current or 'none'}**")
        domain = st.text_input("Domain", value=current or "", placeholder="example.com")
        cols = st.columns(2)
        if cols[0].button("Claim domain", type="primary", disabled=not domain.strip()):
            try:
                st.session_state["tenant"] = client.set_sso_domain(domain.strip())
                st.success(f"Claimed {domain.strip()}.")
            except APIError as exc:
                handle_api_error(exc)
        if current and cols[1].button("Release domain"):
            try:
                st.session_state["tenant"] = client.set_sso_domain(None)
                st.success("Released.")
            except APIError as exc:
                handle_api_error(exc)

with feedback_tab:
    st.caption("Helpful and not-helpful ratings from the Chat page. Not-helpful questions can be exported in the "
               "evaluation-dataset format and added to the benchmark.")
    choices = {"All": None, "Not helpful": -1, "Helpful": 1}
    rating = st.segmented_control("Show", list(choices), default="All", key="feedback-filter") or "All"
    try:
        rows = client.feedback(choices[rating])
    except APIError as exc:
        handle_api_error(exc)
        rows = []
    if rows:
        st.dataframe(
            pd.DataFrame([{
                "rating": "Helpful" if r.get("rating", 0) > 0 else "Not helpful", "question": r.get("question"),
                "answer": (r.get("answer") or "")[:200], "comment": r.get("comment") or "",
                "strategy": r.get("retrieval_strategy"),
                "when": pd.to_datetime(r.get("created_at"), utc=True).tz_localize(None),
            } for r in rows]),
            hide_index=True, width="stretch",
            column_config={"rating": st.column_config.TextColumn("Rating", width="small"),
                           "question": st.column_config.TextColumn("Question", width="large"),
                           "answer": st.column_config.TextColumn("Answer", width="large"),
                           "comment": "Comment", "strategy": "Strategy",
                           "when": st.column_config.DatetimeColumn("When (UTC)", format="YYYY-MM-DD HH:mm")})
    else:
        ui.empty_state("rate_review", "No feedback yet",
                       "Ratings given with the Helpful and Not helpful buttons in Chat show up here.")
    if st.button("Export not-helpful questions as evaluation items", icon=":material/download:"):
        try:
            dataset = client.feedback_evaluation_questions()
        except APIError as exc:
            handle_api_error(exc)
        else:
            st.download_button("Download JSON", json.dumps(dataset, indent=2).encode(), "feedback-questions.json",
                               "application/json", icon=":material/file_download:")
