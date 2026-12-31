"""Agent trace (timeline) and live status lines for the streaming chat."""

from __future__ import annotations

from typing import Any

import streamlit as st

from components.ui import chip, esc

STEP_LABELS = {
    "answer_cache": "Answer Cache",
    "analyze_query": "Query Analyzer",
    "vector_search": "Vector Search",
    "graph_search": "Graph Search",
    "hybrid_search": "Hybrid Search (Graph + Vector)",
    "grade_context": "Evidence Grading",
    "rewrite_query": "Query Rewriting",
    "generate_answer": "Answer Generation",
    "verify_answer": "Verification",
    "finalize": "Memory Update",
}


def _names(values: Any) -> str:
    if isinstance(values, list | tuple):
        return ", ".join(str(v) for v in values) or "none"
    return str(values) if values not in (None, "") else "none"


def _detail_html(step: dict[str, Any]) -> str:
    """One line of detail for a trace step. Values are escaped; only the tags below are trusted markup."""
    d = step.get("detail") or {}
    name = step.get("step")
    if name == "answer_cache":
        return "Same question answered before, so the stored answer was reused" if d.get("hit") else "No stored answer"
    if name == "analyze_query":
        understood = f"Understood as <i>{esc(d['understood_as'])}</i><br>" if d.get("understood_as") else ""
        return (f"{understood}Strategy <b>{esc(d.get('strategy'))}</b> · intent <code>{esc(d.get('intent'))}</code> · "
                f"entities {esc(_names(d.get('entities')))}")
    if name and name.endswith("_search"):
        extra = f" · candidates {esc(_names(d.get('candidates')))}" if d.get("candidates") else ""
        cached = " · cached" if d.get("cached") else ""
        return f"{esc(d.get('chunks', 0))} chunks · {esc(d.get('facts', 0))} graph facts{extra}{cached}"
    if name == "grade_context":
        verdict = "sufficient" if d.get("sufficient") else "insufficient"
        return f"Evidence grade <b>{esc(d.get('grade'))}</b> ({verdict}, {esc(d.get('method'))})"
    if name == "rewrite_query":
        return f"Attempt {esc(d.get('attempt'))}: <code>{esc(d.get('rewritten_query'))}</code> → {esc(d.get('strategy'))}"
    if name == "generate_answer":
        return f"{esc(d.get('method'))} · {esc(d.get('citations', 0))} citations"
    if name == "verify_answer":
        return (f"passed={esc(d.get('passed'))} · support={esc(d.get('support'))} · "
                f"confidence={esc(d.get('confidence'))}")
    return ""


def _status_flag(status: str | None) -> tuple[str, str]:
    """(css class, chip html) for a step. Done steps get a plain marker; anything else also gets a word and an icon."""
    if status in ("done", None):
        return "", ""
    if status == "failed":  # e.g. the verifier did not pass the draft answer
        return "is-warn", chip("Not passed", "warn", "warning")
    return "is-fail", chip("Error" if status == "error" else str(status).title(), "bad", "error")


def render_trace(trace: list[dict[str, Any]]) -> None:
    """Vertical timeline of the agent's steps (marker colour plus a word for steps that did not go well)."""
    if not trace:
        st.caption("No trace recorded for this answer.")
        return
    items = []
    for step in trace:
        cls, flag = _status_flag(step.get("status"))
        label = STEP_LABELS.get(step.get("step", ""), step.get("step"))
        ms = f'<span class="ui-t-ms">{esc(step["latency_ms"])} ms</span>' if step.get("latency_ms") is not None else ""
        detail = _detail_html(step)
        body = f'<div class="ui-t-detail">{detail}</div>' if detail else ""
        items.append(f'<li class="{cls}"><b>{esc(label)}</b>{ms} {flag}{body}</li>')
    st.html(f'<ul class="ui-timeline">{"".join(items)}</ul>')


def describe_event(event: str, data: dict[str, Any]) -> str | None:
    """One markdown line for the live status box while the agent works."""
    if event == "query_analyzed":
        return (f":material/search: Query analyzed → strategy **{data.get('retrieval_strategy')}** "
                f"(intent `{data.get('intent')}`, entities {_names(data.get('entities'))})")
    if event == "retrieval_started":
        return (f":material/travel_explore: {data.get('strategy', '').title()} search "
                f"(attempt {data.get('attempt')}) — `{data.get('tool')}`")
    if event == "retrieval_completed":
        return (f":material/check_circle: {data.get('strategy', '').title()} search done — {data.get('chunks')} chunks, "
                f"{data.get('facts')} facts in {data.get('latency_ms')} ms")
    if event == "reasoning":
        return f":material/psychology: {data.get('message')}"
    if event == "verification":
        ok = data.get("passed")
        icon = ":material/verified_user:" if ok else ":material/warning:"
        return f"{icon} Verification {'passed' if ok else 'failed'} (support {data.get('support_score')})"
    return None
