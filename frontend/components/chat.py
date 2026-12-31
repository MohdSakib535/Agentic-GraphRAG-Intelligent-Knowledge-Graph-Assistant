"""Chat message rendering: answer, source chips, result chips and one compact evidence panel."""

from __future__ import annotations

from typing import Any

import pandas as pd
import streamlit as st
from streamlit.delta_generator import DeltaGenerator

from components import ui
from components.agent_status import render_trace
from components.citations import render_source_chips, render_source_details
from services.api_client import APIError
from utils.session import get_client

AVATARS = {"user": ":material/person:", "assistant": ":material/hub:"}

# strategy -> (icon, label, what it means)
STRATEGIES: dict[str, tuple[str, str, str]] = {
    "VECTOR": ("search", "Vector search", "Found passages whose meaning is close to the question"),
    "GRAPH": ("hub", "Graph search", "Followed relationships between entities in the knowledge graph"),
    "HYBRID": ("merge_type", "Hybrid search", "Combined graph relationships with similar passages"),
    "DIRECT": ("psychology", "Direct answer", "Answered without searching the knowledge base"),
}


def chat_message(role: str) -> DeltaGenerator:
    return st.chat_message(role, avatar=AVATARS.get(role))


def strategy_label(strategy: str | None) -> str:
    key = str(strategy or "").upper()
    return STRATEGIES[key][1] if key in STRATEGIES else key.title()


def format_latency(ms: Any) -> str:
    value = float(ms or 0)
    return f"{value:.0f} ms" if value < 1000 else f"{value / 1000:.1f} s"


def meta_chips(result: dict[str, Any]) -> list[str]:
    """How the answer was produced: strategy, confidence, retries, time, cache."""
    items: list[str] = []
    strategy = str(result.get("retrieval_strategy") or "").upper()
    if strategy:
        icon_name, label, hint = STRATEGIES.get(strategy, ("hub", strategy.title(), "Retrieval strategy"))
        items.append(ui.chip(label, "brand", icon_name, title=hint))
    if result.get("confidence") is not None:
        items.append(ui.confidence_chip(result["confidence"]))
    if retries := int(result.get("retry_count") or 0):
        items.append(ui.chip(f"{retries} {'retry' if retries == 1 else 'retries'}", "warn", "replay",
                             title="The first search was not enough, so the agent rewrote the question and searched again"))
    if result.get("latency_ms"):
        items.append(ui.chip(format_latency(result["latency_ms"]), "neutral", "timer", title="Time taken to answer"))
    if result.get("cached"):
        items.append(ui.chip("Cached", "info", "bolt", title="Served from the answer cache"))
    return items


def render_meta(result: dict[str, Any]) -> None:
    ui.chips(meta_chips(result))


def render_graph_facts(facts: list[dict[str, Any]]) -> None:
    frame = pd.DataFrame([{"source": f["source"], "relationship": f["relationship"], "target": f["target"],
                           "hops": f.get("hops", 1), "score": round(float(f.get("score", 0)), 2)} for f in facts])
    st.dataframe(frame, hide_index=True, width="stretch", column_config={
        "source": "From", "relationship": "Relationship", "target": "To",
        "hops": st.column_config.NumberColumn("Hops", format="%d"),
        "score": st.column_config.NumberColumn("Score", format="%.2f"),
    })


def chunks_html(chunks: list[dict[str, Any]]) -> str:
    items = []
    for c in chunks:
        where = c.get("source_filename") or "document"
        if c.get("page_number"):
            where += f", page {c['page_number']}"
        meta = f"score {float(c.get('score', 0)):.3f}"
        if retrievers := ", ".join(c.get("retrievers") or []):
            meta += f" · {retrievers}"
        items.append(f'<li><div class="ui-evid__head"><span>{ui.esc(where)}</span>'
                     f'<span class="ui-evid__meta">{ui.esc(meta)}</span></div><p>{ui.esc((c.get("text") or "")[:600])}</p></li>')
    return f'<ul class="ui-evid">{"".join(items)}</ul>'


def render_evidence(result: dict[str, Any]) -> None:
    """One collapsed panel behind the answer. Tabs for what exists: sources, graph facts, chunks, agent steps."""
    sources = result.get("sources") or []
    facts = result.get("graph_evidence") or []
    chunks = result.get("retrieved_chunks") or []
    trace = result.get("trace") or []
    labels = [
        f":material/format_quote: Sources ({len(sources)})" if sources else "",
        f":material/hub: Graph facts ({len(facts)})" if facts else "",
        f":material/article: Chunks ({len(chunks)})" if chunks else "",
        f":material/timeline: Agent steps ({len(trace)})" if trace else "",
    ]
    shown = [label for label in labels if label]
    if not shown:
        return
    with st.expander("Evidence and reasoning", icon=":material/fact_check:"):
        tabs = iter(st.tabs(shown))
        if sources:
            with next(tabs):
                render_source_details(sources)
        if facts:
            with next(tabs):
                render_graph_facts(facts)
        if chunks:
            with next(tabs):
                st.html(chunks_html(chunks))
        if trace:
            with next(tabs):
                render_trace(trace)


def render_assistant_result(result: dict[str, Any], show_answer: bool = True) -> None:
    if show_answer:
        st.markdown(result.get("answer", ""))
    render_source_chips(result.get("sources") or [])
    render_meta(result)
    if result.get("rewritten_query"):
        st.html(f'<div class="ui-note">{ui.icon("edit_note")} Rewritten question: '
                f'<i>{ui.esc(result["rewritten_query"])}</i></div>')
    render_evidence(result)


def render_feedback(message_id: str | None, current: int | None = None) -> None:
    """Helpful / not helpful on an answer. Ratings feed the admin feedback view and the evaluation set."""
    if not message_id:
        return
    key = f"fb-{message_id}"
    rating = st.session_state.get(key, current)
    with st.container(horizontal=True, vertical_alignment="center", gap="small"):
        for value, label, icon_name, hint in (
            (1, "Helpful", ":material/thumb_up:", "This answer helped"),
            (-1, "Not helpful", ":material/thumb_down:", "This answer missed the point"),
        ):
            if st.button(label, key=f"{key}-{value}", icon=icon_name, help=hint,
                         type="primary" if rating == value else "tertiary"):
                try:
                    if rating == value:
                        get_client().clear_rating(message_id)
                        st.session_state[key] = None
                    else:
                        get_client().rate_message(message_id, value)
                        st.session_state[key] = value
                except APIError as exc:
                    st.error(str(exc))
                st.rerun()
        if rating:
            st.caption("Thanks for the feedback!" if rating > 0 else "Thanks — this question is flagged for review.")


def render_stored_message(message: dict[str, Any]) -> None:
    """Render a message loaded from the conversation history API."""
    with chat_message(message["role"]):
        st.markdown(message["content"])
        if message["role"] == "assistant":
            trace = message.get("trace") or {}
            render_assistant_result({
                "sources": message.get("sources") or [],
                "retrieval_strategy": message.get("retrieval_strategy"),
                "confidence": message.get("confidence"),
                "retry_count": sum(1 for step in trace.get("steps") or [] if step.get("step") == "rewrite_query"),
                "latency_ms": message.get("latency_ms") or 0,
                "graph_evidence": trace.get("graph_evidence") or [],
                "retrieved_chunks": trace.get("retrieved_chunks") or [],
                "trace": trace.get("steps") or [],
                "rewritten_query": trace.get("rewritten_query"),
            }, show_answer=False)
            render_feedback(message.get("id"), message.get("feedback"))
