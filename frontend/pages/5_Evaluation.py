"""Evaluation: compare Vector RAG vs GraphRAG vs Agentic GraphRAG."""

from __future__ import annotations

import time

import pandas as pd
import streamlit as st

from components import charts, ui
from services.api_client import APIError
from utils.session import handle_api_error

SYSTEM_LABELS = {"vector_rag": "Vector RAG", "graph_rag": "GraphRAG", "agentic_graphrag": "Agentic GraphRAG"}
SHORT_LABELS = {"vector_rag": "Vector", "graph_rag": "Graph", "agentic_graphrag": "Agentic"}
METRICS = {"accuracy": "Accuracy", "faithfulness": "Faithfulness", "context_relevance": "Context relevance",
           "retrieval_recall": "Retrieval recall"}

client = ui.page_setup("Evaluation", icon_name="science",
                       subtitle="Compare Vector RAG, GraphRAG and Agentic GraphRAG on the same benchmark questions.")


def humanize(name: str) -> str:
    return name.replace("_", " ").capitalize()


try:
    dataset = client.evaluation_dataset()
except APIError as exc:
    handle_api_error(exc)
    st.stop()
categories = sorted({q["category"] for q in dataset["questions"]})

with st.expander("Run a new evaluation", icon=":material/play_arrow:"):
    systems = st.multiselect("Systems", list(SYSTEM_LABELS), default=list(SYSTEM_LABELS),
                             format_func=SYSTEM_LABELS.get)
    cats = st.multiselect("Categories (empty = all)", categories, format_func=humanize)
    if st.button("Run evaluation", type="primary", icon=":material/play_arrow:", disabled=not systems):
        try:
            run = client.run_evaluation(systems, cats or None)
            st.session_state["eval_run"] = run["id"]
            st.success(f"Evaluation run {run['id'][:8]}… queued.")
        except APIError as exc:
            handle_api_error(exc)

try:
    data = client.evaluation_results()
except APIError as exc:
    handle_api_error(exc)
    st.stop()
run = data.get("run")
if not run:
    ui.empty_state("science", "No evaluation results yet",
                   f"The benchmark has {dataset['total']} questions across {len(categories)} categories: "
                   f"{', '.join(humanize(c) for c in categories)}. Start a run above to see how the systems compare.")
    st.stop()
if run["status"] in ("QUEUED", "RUNNING"):
    with st.container(border=True):
        ui.chips([ui.status_chip(run["status"]), ui.chip(f"Run {run['id'][:8]}", "neutral", "tag")])
        st.write("The systems are answering the benchmark questions. This page refreshes by itself.")
    time.sleep(3)
    st.rerun()
if run["status"] == "FAILED":
    st.error(f"Last run failed: {run.get('error_message')}")
    st.stop()

summary = {k: v for k, v in (run.get("summary") or {}).items() if k in SYSTEM_LABELS}
finished = str(run.get("finished_at"))[:19].replace("T", " ")
ui.chips([ui.chip(f"Run {run['id'][:8]}", "neutral", "tag"),
          ui.chip(f"{run['question_count']} questions", "neutral", "quiz"),
          ui.chip(f"Finished {finished} UTC", "neutral", "schedule")])

# ------------------------------------------------------------------ headline
best_key = "agentic_graphrag" if "agentic_graphrag" in summary else next(iter(summary), None)
best = summary.get(best_key) or {}
base = summary.get("vector_rag") if best_key != "vector_rag" else None
who = SHORT_LABELS.get(best_key or "", "Best system")


def vs_baseline(metric: str) -> dict[str, str]:
    """st.metric delta arguments: the change against Vector RAG (a zero change is shown neutral, without an arrow)."""
    if not base or metric not in best or metric not in base:
        return {}
    diff = float(best[metric]) - float(base[metric])
    if abs(diff) < 0.005:
        return {"delta": "No change", "delta_color": "off", "delta_arrow": "off", "delta_description": "vs Vector RAG"}
    return {"delta": f"{diff:+.2f}", "delta_description": "vs Vector RAG"}


row = st.columns(4)
row[0].metric("Evaluation questions", run["question_count"], icon=":material/quiz:", border=True, height="stretch")
row[1].metric(f"{who} accuracy", f"{best.get('accuracy', 0):.2f}", icon=":material/target:", border=True,
              height="stretch", **vs_baseline("accuracy"))
row[2].metric(f"{who} faithfulness", f"{best.get('faithfulness', 0):.2f}", icon=":material/verified:", border=True,
              height="stretch", **vs_baseline("faithfulness"))
row[3].metric("Routing accuracy", f"{best.get('routing_accuracy') or 0:.2f}", icon=":material/alt_route:", border=True,
              height="stretch")

# ---------------------------------------------------------------- comparison
ui.section("System comparison", "Scores run from 0 to 1 (higher is better). Latency is in milliseconds (lower is better).")
ordered = sorted(summary, key=charts.SYSTEM_ORDER.index)  # same order as the legends below
table = pd.DataFrame([{"system": SYSTEM_LABELS[s], **{m: summary[s][m] for m in METRICS},
                       "avg_latency_ms": summary[s]["avg_latency_ms"], "avg_token_usage": summary[s]["avg_token_usage"]}
                      for s in ordered]).set_index("system")
st.dataframe(table, width="stretch", column_config={
    "_index": "System", **{m: st.column_config.NumberColumn(label, format="%.2f") for m, label in METRICS.items()},
    "avg_latency_ms": st.column_config.NumberColumn("Avg latency (ms)", format="%d"),
    "avg_token_usage": st.column_config.NumberColumn("Avg tokens", format="%d"),
})
quality_col, latency_col = st.columns(2, gap="medium")
with quality_col, st.container(border=True):
    st.markdown("**Quality metrics**")
    quality = pd.DataFrame([{"metric": label, "system": s, "score": v[m]}
                            for s, v in summary.items() for m, label in METRICS.items()])
    charts.grouped_bars(quality, x="metric", series="system", value="score", series_order=charts.SYSTEM_ORDER,
                        x_order=list(METRICS.values()), y_title="Score", y_max=1, y_format=".2f",
                        series_labels=SYSTEM_LABELS, key="eval-quality")
with latency_col, st.container(border=True):
    st.markdown("**Average latency per question** (lower is better)")
    swatch = dict(zip(ordered, charts.series_colors(ordered, charts.SYSTEM_ORDER), strict=True))
    charts.ranked_bars({SYSTEM_LABELS[s]: summary[s]["avg_latency_ms"] for s in ordered}, label="Average latency",
                       colors={SYSTEM_LABELS[s]: swatch[s] for s in ordered}, unit=" ms", key="eval-latency")

# ---------------------------------------------------------------- categories
ui.section("Accuracy by category")
by_cat = pd.DataFrame([{"category": humanize(cat), "system": s, "accuracy": acc}
                       for s, v in summary.items() for cat, acc in (v.get("by_category") or {}).items()])
if by_cat.empty:
    ui.empty_state("category", "No category breakdown", "This run did not report accuracy per category.")
else:
    with st.container(border=True):
        charts.grouped_bars(by_cat, x="category", series="system", value="accuracy", series_order=charts.SYSTEM_ORDER,
                            x_order=[humanize(c) for c in categories], y_title="Accuracy", y_max=1, y_format=".2f",
                            series_labels=SYSTEM_LABELS, key="eval-categories")
    st.dataframe(by_cat.pivot(index="category", columns="system", values="accuracy")
                 .rename(columns=SYSTEM_LABELS), width="stretch",
                 column_config={label: st.column_config.NumberColumn(label, format="%.2f")
                                for label in SYSTEM_LABELS.values()})

# ----------------------------------------------------------------- questions
ui.section("Per-question results")
rows = pd.DataFrame(data["results"])
present = [s for s in SYSTEM_LABELS if not rows.empty and s in set(rows["system"])]
if not present:
    ui.empty_state("quiz", "No per-question results", "The run finished without question-level results.")
else:
    system_pick = st.segmented_control("System", present, format_func=SYSTEM_LABELS.get, default=present[-1],
                                       key="eval-system") or present[-1]
    view = rows[rows["system"] == system_pick][["question_id", "category", "question", "expected_strategy",
                                                "selected_strategy", "correctness", "faithfulness",
                                                "retrieval_recall", "latency_ms", "answer"]]
    st.dataframe(view, hide_index=True, width="stretch", column_config={
        "question_id": st.column_config.TextColumn("ID", width="small"),
        "category": st.column_config.TextColumn("Category", width="small"),
        "question": st.column_config.TextColumn("Question", width="large"),
        "expected_strategy": st.column_config.TextColumn("Expected route", width="small"),
        "selected_strategy": st.column_config.TextColumn("Chosen route", width="small"),
        "correctness": st.column_config.ProgressColumn("Correct", min_value=0, max_value=1, format="%.2f"),
        "faithfulness": st.column_config.ProgressColumn("Faithful", min_value=0, max_value=1, format="%.2f"),
        "retrieval_recall": st.column_config.ProgressColumn("Recall", min_value=0, max_value=1, format="%.2f"),
        "latency_ms": st.column_config.NumberColumn("Latency (ms)", format="%d"),
        "answer": st.column_config.TextColumn("Answer", width="large"),
    })
