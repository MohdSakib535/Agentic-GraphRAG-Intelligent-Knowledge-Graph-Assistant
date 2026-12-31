"""Chat with the agent: live activity (SSE), sources that open the document, evidence and trace."""

from __future__ import annotations

from functools import partial

import streamlit as st

from components import ui
from components.agent_status import describe_event
from components.chat import (
    chat_message,
    format_latency,
    render_assistant_result,
    render_feedback,
    render_scope,
    render_stored_message,
)
from services.api_client import APIError
from utils.session import handle_api_error

INTRO = ("Ask in English, Hindi or Hinglish. The agent picks vector, graph or hybrid search and cites its sources: "
         "click one to open the document.")

client = ui.page_setup("Chat", icon_name="chat", narrow=True, header=False)
conversation_id = st.session_state.get("conversation_id")

try:
    conversations = client.conversations()
    documents = client.processed_documents()
except APIError as exc:
    handle_api_error(exc)
    conversations, documents = [], []


active = next((c for c in conversations if c["id"] == conversation_id), None)


def switch_conversation(target: str | None) -> None:
    """Point the page at another conversation (``None`` = a new one). Stored messages are loaded further down."""
    st.session_state["conversation_id"] = target
    st.session_state["messages"] = None if target else []
    st.session_state.pop("export", None)


def open_conversation(target: str | None) -> None:
    switch_conversation(target)
    st.rerun()


def delete_conversation(target: str) -> None:
    client.delete_conversation(target)
    switch_conversation(None)


# ------------------------------------------------------------------ sidebar
with st.sidebar:
    ui.label("Conversations")
    if st.button("New chat", icon=":material/add:", type="primary", width="stretch", key="new-chat"):
        open_conversation(None)
    with st.container(key="convlist"):
        if not conversations:
            st.caption("Your conversations will show up here.")
        for conv in conversations[:30]:
            is_open = conv["id"] == conversation_id
            if st.button((conv.get("title") or "Untitled")[:80], key=f"conv-{conv['id']}", width="stretch",
                         type="secondary" if is_open else "tertiary"):
                open_conversation(conv["id"])

    with st.expander("Chat options", icon=":material/tune:"):
        streaming = st.toggle("Show agent activity live", value=True,
                              help="Streams every step the agent takes while it works (server-sent events).")
        if conversation_id:
            ui.label("Export this chat")
            fmt = st.radio("Format", ["Markdown", "PDF"], horizontal=True, label_visibility="collapsed")
            if st.button("Prepare export", icon=":material/download:", width="stretch"):
                try:
                    st.session_state["export"] = (fmt, client.export_conversation(conversation_id, fmt.lower()))
                except APIError as exc:
                    st.error(str(exc))
            if export := st.session_state.get("export"):
                ext, mime = (".pdf", "application/pdf") if export[0] == "PDF" else (".md", "text/markdown")
                st.download_button(f"Download {export[0]}", export[1], file_name=f"conversation{ext}", mime=mime,
                                   icon=":material/file_download:", width="stretch")
            if st.button("Delete this chat", icon=":material/delete:", width="stretch", key="ask-delete-chat"):
                ui.confirm_dialog("Delete chat", (active or {}).get("title") or "This conversation",
                                  "The conversation and all of its messages are deleted. This cannot be undone.",
                                  partial(delete_conversation, conversation_id), icon_name="chat",
                                  done="Chat deleted.")

# --------------------------------------------------------------------- page
ui.page_header("Chat", "chat", ui.md((active or {}).get("title")) or INTRO)
chosen, language = render_scope(documents) if documents else ([], "auto")

if st.session_state.get("messages") is None and conversation_id:
    try:
        st.session_state["messages"] = [
            {"role": m["role"], "stored": m} for m in client.conversation_messages(conversation_id)
        ]
    except APIError as exc:
        handle_api_error(exc)
        st.session_state["messages"] = []
messages = st.session_state.setdefault("messages", []) or []

queued = st.session_state.pop("queued_prompt", None)  # set by a suggestion click on the previous run
prompt = st.chat_input("Ask about your knowledge base…", max_chars=4000) or queued

if not messages and not prompt:
    if documents:
        ui.empty_state("hub", "What would you like to know?",
                       "Answers come from the documents you chose, with numbered sources you can open." if chosen else
                       "Answers come from your documents and knowledge graph, with numbered sources you can open.")
        try:
            questions = client.suggested_questions("en" if language == "auto" else language, chosen)
        except APIError:
            questions = []  # only a help to get started
        if picked := ui.suggestions(questions, key="try"):
            st.session_state["queued_prompt"] = picked
            st.rerun()
        st.caption("After the first answer, try a follow-up such as “What technologies does that project use?” "
                   "The agent remembers the conversation.")
    else:
        ui.empty_state("upload_file", "Add your first document",
                       "Answers come from your own documents. As soon as one is processed, you can ask about it here.")
        with st.container(horizontal=True, horizontal_alignment="center"):
            st.page_link("pages/2_Documents.py", label="Go to Documents", icon=":material/arrow_forward:")

question = ""
for msg in messages:
    if msg["role"] == "user":
        question = msg["stored"]["content"] if "stored" in msg else msg["content"]
    if "stored" in msg:
        render_stored_message(msg["stored"], question)
    elif msg["role"] == "user":
        with chat_message("user"):
            st.markdown(msg["content"])
    else:
        with chat_message("assistant"):
            render_assistant_result(msg["result"], question=question)
            render_feedback(msg["result"].get("message_id"))

if prompt:
    messages.append({"role": "user", "content": prompt})
    with chat_message("user"):
        st.markdown(prompt)
    with chat_message("assistant"):
        result = None
        try:
            if streaming:
                status = st.status("Analyzing your question…", expanded=True)
                answer_box = st.empty()
                tokens: list[str] = []
                for event in client.chat_stream(prompt, conversation_id, chosen, language):
                    name, data = event["event"], event["data"]
                    if name == "token":
                        tokens.append(data.get("text", ""))
                        answer_box.markdown("".join(tokens) + "▌")
                    elif name == "completed":
                        result = data
                    elif name == "error":
                        err = data.get("error", {})
                        st.error(f"{err.get('code')}: {err.get('message')}")
                    else:
                        line = describe_event(name, data)
                        if line:
                            status.write(line)
                            if name == "retrieval_started":
                                status.update(label=f"{data.get('strategy', '').title()} search…")
                            elif name == "reasoning":
                                status.update(label=data.get("message", "Reasoning…"))
                if result:
                    steps = len(result.get("trace") or [])
                    status.update(label=f"Answered in {format_latency(result.get('latency_ms'))} · "
                                        f"{steps} {'step' if steps == 1 else 'steps'}",
                                  state="complete", expanded=False)
                    answer_box.markdown(result["answer"])
                else:
                    status.update(label="Something went wrong", state="error")
            else:
                with st.spinner("The agent is working… (analyze → retrieve → grade → answer → verify)"):
                    result = client.chat(prompt, conversation_id, chosen, language)
                st.markdown(result["answer"])
        except APIError as exc:
            handle_api_error(exc)
        if result:
            render_assistant_result(result, show_answer=False, question=prompt)
            render_feedback(result.get("message_id"))
            st.session_state["conversation_id"] = result["conversation_id"]
            st.session_state.pop("export", None)
            messages.append({"role": "assistant", "result": result})
    st.session_state["messages"] = messages
    if result and conversation_id is None:
        st.rerun()  # a brand-new chat now exists: redraw so the sidebar lists it and marks it as open
