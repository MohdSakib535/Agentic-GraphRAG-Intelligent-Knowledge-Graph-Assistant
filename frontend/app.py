"""Agentic GraphRAG - Streamlit entry point.

Uses ``st.navigation`` so that unauthenticated visitors only see the login page;
the protected pages are registered only after a successful login.
"""

from __future__ import annotations

import base64

import streamlit as st

from components import ui
from services.api_client import PUBLIC_API_URL, APIError
from utils.session import get_client, handle_api_error, is_admin, is_authenticated, set_session

SSO_ERRORS = {
    "GOOGLE_EMAIL_UNVERIFIED": "Your Google email address is not verified.",
    "GOOGLE_DOMAIN_NOT_ALLOWED": "Your Google account's domain is not allowed on this deployment.",
    "GOOGLE_STATE_INVALID": "The sign-in request expired. Please try again.",
    "GOOGLE_LOGIN_CANCELLED": "Google sign-in was cancelled.",
    "ACCOUNT_DISABLED": "This account is disabled. Contact your workspace administrator.",
    "ACCOUNT_EXISTS_UNVERIFIED": ("An account with this email already exists but its address was never verified. "
                                  "Use 'Forgot password' to prove you own it, then sign in with Google."),
}

HERO_FEATURES = [
    ("hub", "Graph and vector search together",
     "Questions are answered from a knowledge graph of your documents and from semantic search."),
    ("fact_check", "Grounded answers with citations",
     "Every answer is graded and verified against the evidence. No evidence means no guess."),
    ("lock", "Private to your workspace",
     "Workspaces are isolated, and documents can be restricted to access groups."),
]
HERO_ART = (
    '<svg class="ui-hero__art" viewBox="0 0 200 200" fill="none" stroke="#fff" stroke-width="3" aria-hidden="true">'
    '<line x1="40" y1="50" x2="150" y2="35"/><line x1="40" y1="50" x2="85" y2="130"/>'
    '<line x1="150" y1="35" x2="85" y2="130"/><line x1="150" y1="35" x2="165" y2="120"/>'
    '<line x1="85" y1="130" x2="165" y2="120"/><line x1="85" y1="130" x2="60" y2="180"/>'
    '<g fill="#fff"><circle cx="40" cy="50" r="14"/><circle cx="150" cy="35" r="11"/>'
    '<circle cx="85" cy="130" r="16"/><circle cx="165" cy="120" r="10"/><circle cx="60" cy="180" r="9"/></g></svg>'
)


def _logo_data_uri() -> str:
    data = (ui.ASSETS / "logo-icon.svg").read_bytes()
    return "data:image/svg+xml;base64," + base64.b64encode(data).decode()


def hero_html() -> str:
    items = "".join(
        f'<li>{ui.icon(name)}<div><b>{ui.esc(title)}</b>{ui.esc(text)}</div></li>' for name, title, text in HERO_FEATURES
    )
    return (
        f'<div class="ui-hero">{HERO_ART}'
        f'<img class="ui-hero__logo" src="{_logo_data_uri()}" alt="" />'
        f"<h2>{ui.esc(ui.BRAND)}</h2>"
        "<p>An assistant that reads your documents, builds a knowledge graph from them and answers questions "
        "with sources you can check.</p>"
        f"<ul>{items}</ul></div>"
    )


def handle_email_links() -> None:
    """Links from password-reset emails land here; the token is removed from the address bar at once."""
    params = st.query_params
    if "reset_token" in params:
        st.session_state["reset_token"] = params["reset_token"]
        st.query_params.clear()


def auth_page_setup(title: str) -> None:
    st.set_page_config(page_title=f"{title} · {ui.BRAND}", page_icon=ui.favicon(), layout="wide")
    ui.apply_theme(login=True)
    with st.container(horizontal=True, horizontal_alignment="right"):  # no sidebar here: switch in the corner
        ui.theme_switch(width="content")


def reset_password_view() -> None:
    auth_page_setup("Reset password")
    _, middle, _ = st.columns([1, 1.6, 1])
    with middle, st.container(border=True):
        st.markdown("### Choose a new password")
        st.caption("You will be signed out everywhere and can then log in with the new password.")
        with st.form("reset", border=False):
            new = st.text_input("New password", type="password", autocomplete="new-password",
                                help="At least 8 characters with upper- and lower-case letters and a digit.")
            confirm = st.text_input("Confirm new password", type="password", autocomplete="new-password")
            submitted = st.form_submit_button("Set password", type="primary", width="stretch")
        if submitted:
            if new != confirm:
                st.error("Passwords do not match.")
                return
            try:
                get_client().reset_password(st.session_state["reset_token"], new)
            except APIError as exc:
                st.error(str(exc))
                return
            st.session_state.pop("reset_token", None)
            st.session_state["notice"] = (
                "Password changed. You were signed out everywhere - log in with the new password.")
            st.rerun()
        if st.button("Cancel", type="tertiary"):
            st.session_state.pop("reset_token", None)
            st.rerun()


def handle_sso_redirect() -> None:
    """Google sign-in returns here with a single-use ``sso_code`` that is traded for tokens server-side."""
    params = st.query_params
    if "sso_error" in params:
        st.session_state["sso_error"] = SSO_ERRORS.get(params["sso_error"], "Google sign-in failed. Please try again.")
        st.query_params.clear()
    elif "sso_code" in params:
        code = params["sso_code"]
        st.query_params.clear()  # never leave the code in the address bar
        client = get_client()
        try:
            set_session(client, client.google_exchange(code))
        except APIError as exc:
            st.session_state["sso_error"] = str(exc)


def google_button() -> None:
    try:
        providers = st.session_state.get("auth_providers") or get_client().auth_providers()
        st.session_state["auth_providers"] = providers
    except APIError:
        return
    if providers.get("google"):
        st.link_button("Continue with Google", f"{PUBLIC_API_URL}/auth/google/login", icon=":material/login:",
                       width="stretch")
        st.caption("or use your email and password")


def demo_box() -> None:
    """'Try the demo': one click creates the demo user + sample documents and shows the credentials.

    The backend serves this only outside production (404 otherwise), so nothing is shown there.
    """
    client = get_client()
    try:
        demo = client.demo_status()
    except APIError:
        return
    st.divider()
    st.markdown("**Try the demo**")
    if not demo.get("ready") or not demo.get("documents", {}).get("total"):
        st.caption("Creates a demo account with sample documents (team directory, projects, architecture) "
                   "so you can try chat and the graph right away.")
        if st.button("Create demo workspace", icon=":material/rocket_launch:", width="stretch"):
            with st.spinner("Creating the demo workspace..."):
                try:
                    client.demo_setup()
                except APIError as exc:
                    st.error(str(exc))
                    return
            st.rerun()
        return
    docs = demo["documents"]
    st.caption("Demo workspace is ready. Use these credentials:")
    st.code(f"Email:    {demo['email']}\nPassword: {demo['password']}", language=None)
    pending = docs["total"] - docs["completed"] - docs["failed"]
    if pending:
        st.caption(f"{docs['completed']} of {docs['total']} sample documents processed. "
                   "The rest keep processing in the background; you can log in now.")
    else:
        st.caption(f"{docs['completed']} of {docs['total']} sample documents processed.")
    if st.button("Log in as demo user", type="primary", icon=":material/login:", width="stretch"):
        try:
            set_session(client, client.login(demo["email"], demo["password"]))
        except APIError as exc:
            st.error(f"{exc}. If the demo password was changed, reset it with 'Forgot password?'.")
        else:
            st.rerun()


def login_view() -> None:
    auth_page_setup("Log in")
    left, right = st.columns([1.1, 1], gap="large", vertical_alignment="center")
    with left:
        st.html(hero_html())
    with right, st.container(border=True):
        st.markdown("### Welcome")
        st.caption("Sign in to your workspace, or create a new one.")
        if error := st.session_state.pop("sso_error", None):
            st.error(error)
        if notice := st.session_state.pop("notice", None):
            st.success(notice)
        google_button()
        login_tab, register_tab = st.tabs(["Log in", "Register"])
        with login_tab:
            with st.form("login", border=False):
                email = st.text_input("Email", autocomplete="username", placeholder="you@company.com")
                password = st.text_input("Password", type="password", autocomplete="current-password")
                submitted = st.form_submit_button("Log in", type="primary", width="stretch")
            if submitted:
                client = get_client()
                try:
                    data = client.login(email.strip(), password)
                except APIError as exc:
                    st.error(str(exc))
                else:
                    set_session(client, data)
                    st.rerun()
            with st.expander("Forgot password?"):
                with st.form("forgot", border=False):
                    forgot_email = st.text_input("Account email", key="forgot_email", placeholder="you@company.com")
                    if st.form_submit_button("Email me a reset link", width="stretch"):
                        try:
                            st.success(get_client().forgot_password(forgot_email.strip())["status"])
                        except APIError as exc:
                            st.error(str(exc))
        with register_tab:
            with st.form("register", border=False):
                full_name = st.text_input("Full name")
                r_email = st.text_input("Work email", placeholder="you@company.com")
                tenant = st.text_input("Organisation / workspace name",
                                       help="A new isolated workspace is created for you.")
                r_password = st.text_input("Password", type="password",
                                           help="At least 8 characters with upper- and lower-case letters and a digit.")
                r_confirm = st.text_input("Confirm password", type="password")
                r_submitted = st.form_submit_button("Create account", type="primary", width="stretch")
            if r_submitted:
                if r_password != r_confirm:
                    st.error("Passwords do not match.")
                else:
                    client = get_client()
                    try:
                        data = client.register(r_email.strip(), r_password, tenant.strip(), full_name.strip() or None)
                    except APIError as exc:
                        st.error(str(exc))
                    else:
                        set_session(client, data)
                        st.toast("Account created. Welcome!")
                        st.rerun()
        demo_box()


# ------------------------------------------------------------------------ home
GET_STARTED = [
    ("documents", "upload_file", "1. Add your documents",
     "Upload PDF, Word, text or Markdown files. They are parsed, split into chunks and turned into a knowledge graph."),
    ("chat", "chat", "2. Ask a question",
     "In English, Hindi or Hinglish. Every answer cites its sources, and a click opens the document at that place."),
    ("graph", "hub", "3. Explore the graph",
     "See the people, projects and technologies found in your documents, and how any two of them are connected."),
]
MORE = [
    ("csv", "table_chart", "Chat with CSV", "Ask analytics questions about a spreadsheet and review the SQL."),
    ("dashboard", "dashboard", "Dashboard", "Documents, graph size and recent activity at a glance."),
    ("evaluation", "science", "Evaluation", "Compare vector RAG, GraphRAG and the agent on a question set."),
    ("settings", "settings", "Settings", "Active models, limits, feature flags, usage and service health."),
]
MORE_ADMIN = [
    ("users", "group", "Users & groups", "Invite people, set roles and access groups, review answer feedback."),
    ("connectors", "cable", "Connectors", "Keep a Google Drive folder in sync with the knowledge base."),
    ("activity", "history", "Activity", "See who signed in, uploaded, changed or deleted something, and when."),
]
AGENT_STEPS = ["Analyze question", "Choose vector, graph or hybrid", "Retrieve evidence", "Grade the evidence",
               "Rewrite and retry (up to 3 times)", "Write answer with citations", "Verify against sources"]


def _link_card(column, key: str, icon_name: str, title: str, body: str, badge: str = "") -> None:
    page = PAGES.get(key) or ADMIN_PAGES[key]
    with column, st.container(border=True):
        st.html(ui.tile_html(icon_name, title, body, badge))
        st.page_link(page, label="Open", icon=":material/arrow_forward:")


def home_view() -> None:
    client = ui.page_setup("Home", icon_name="home", header=False)
    user = st.session_state.get("user") or {}
    tenant = st.session_state.get("tenant") or {}
    name = user.get("full_name") or user.get("email") or ""
    st.title(f"Welcome back, {name.split()[0] if name else 'there'}")
    st.caption("Ask questions across your documents, backed by a knowledge graph and cited evidence.")
    ui.chips([
        ui.chip(tenant.get("name") or "Workspace", "neutral", "domain"),
        ui.chip("Admin" if is_admin() else "Member", "brand", "shield_person" if is_admin() else "person"),
    ])

    docs = entities = relationships = conversations = None
    try:
        doc_stats = client.document_stats()
        graph_stats = client.graph_stats()
        convs = client.conversations()
        docs, entities, relationships, conversations = (
            doc_stats["total_documents"], graph_stats["entities"], graph_stats["relationships"], len(convs))
    except APIError as exc:
        handle_api_error(exc)
    if docs is not None:
        cols = st.columns(4)
        cols[0].metric("Documents", docs, icon=":material/description:", border=True)
        cols[1].metric("Graph entities", entities, icon=":material/hub:", border=True)
        cols[2].metric("Relationships", relationships, icon=":material/share:", border=True)
        cols[3].metric("Conversations", conversations, icon=":material/forum:", border=True)

    st.subheader("Get started")
    done = {"documents": bool(docs), "chat": bool(conversations), "graph": bool(entities)}
    for column, (key, icon_name, title, body) in zip(st.columns(3), GET_STARTED, strict=True):
        badge = ui.chip("Done", "ok", "check") if done.get(key) else ""
        _link_card(column, key, icon_name, title, body, badge)

    st.subheader("More tools")
    more = MORE + (MORE_ADMIN if is_admin() else [])
    for row in range(0, len(more), 3):
        batch = more[row:row + 3]
        for column, (key, icon_name, title, body) in zip(st.columns(3), batch, strict=False):
            _link_card(column, key, icon_name, title, body)

    st.subheader("How the agent answers")
    flow = '<span class="ui-flow__arrow" aria-hidden="true">›</span>'.join(
        ui.chip(label, "brand" if i in (1, 5) else "neutral") for i, label in enumerate(AGENT_STEPS))
    st.html(f'<div class="ui-flow">{flow}</div>')
    st.caption("If the evidence is too weak, the agent says it does not have enough information instead of guessing.")


PAGES = {
    "dashboard": st.Page("pages/1_Dashboard.py", title="Dashboard", icon=":material/dashboard:"),
    "documents": st.Page("pages/2_Documents.py", title="Documents", icon=":material/description:"),
    "chat": st.Page("pages/3_Chat.py", title="Chat", icon=":material/chat:"),
    "csv": st.Page("pages/7_Chat_with_CSV.py", title="Chat with CSV", icon=":material/table_chart:"),
    "graph": st.Page("pages/4_Knowledge_Graph.py", title="Knowledge Graph", icon=":material/hub:"),
    "evaluation": st.Page("pages/5_Evaluation.py", title="Evaluation", icon=":material/science:"),
    "settings": st.Page("pages/6_Settings.py", title="Settings", icon=":material/settings:"),
}
ADMIN_PAGES = {
    "users": st.Page("pages/8_Users.py", title="Users & groups", icon=":material/group:"),
    "connectors": st.Page("pages/9_Connectors.py", title="Connectors", icon=":material/cable:"),
    "activity": st.Page("pages/10_Activity.py", title="Activity", icon=":material/history:"),
}


handle_sso_redirect()
handle_email_links()
if st.session_state.get("reset_token"):
    navigation = st.navigation([st.Page(reset_password_view, title="Reset password", icon=":material/lock_reset:",
                                        default=True)])
elif is_authenticated():
    home = st.Page(home_view, title="Home", icon=":material/home:", default=True)
    sections: dict[str, list] = {"Workspace": [home, *PAGES.values()]}
    if is_admin():
        sections["Administration"] = list(ADMIN_PAGES.values())
    navigation = st.navigation(sections)
else:
    navigation = st.navigation([st.Page(login_view, title="Log in", icon=":material/login:", default=True)])
navigation.run()
