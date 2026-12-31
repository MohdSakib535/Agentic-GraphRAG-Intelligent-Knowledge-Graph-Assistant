"""Settings: effective, non-secret configuration, workspace usage and service health."""

from __future__ import annotations

import streamlit as st

from components import ui
from services.api_client import APIError
from utils.session import handle_api_error

client = ui.page_setup("Settings", icon_name="settings",
                       subtitle="Configuration is managed through environment variables on the server. "
                                "Secrets are never exposed here.")

try:
    cfg = client.settings()
    health = client.health()
except APIError as exc:
    handle_api_error(exc)
    st.stop()

# ------------------------------------------------------------------- health
SERVICE_NAMES = {"postgres": "PostgreSQL", "neo4j": "Neo4j", "redis": "Redis"}
service_chips = []
for name, check in health["checks"].items():
    up = check["status"] == "ok"
    service_chips.append(ui.chip(f"{SERVICE_NAMES.get(name, name.title())} · {'ok' if up else 'down'}",
                                 "ok" if up else "bad", "check_circle" if up else "error"))
if cfg.get("environment"):
    service_chips.append(ui.chip(f"Environment · {cfg['environment']}", "info", "dns"))
ui.chips(service_chips, label="Services")

# -------------------------------------------------------------------- usage
try:
    usage = client.tenant_usage()
except APIError:
    usage = {}
METERS = {"documents": ("Documents", ""), "datasets": ("CSV datasets", ""), "storage_mb": ("Storage", "MB"),
          "questions_today": ("Questions today", ""), "llm_tokens_today": ("AI tokens today", "")}
ui.section("Workspace usage")
with st.container(border=True):
    left, right = st.columns(2, gap="large")
    for i, (key, (label, unit)) in enumerate(METERS.items()):
        item = usage.get(key) or {}
        with left if i < 3 else right:
            st.html(ui.meter(label, item.get("used"), item.get("limit") or 0, unit))
    st.caption(f"Daily allowances reset at {usage.get('resets', '00:00 UTC')}. Limits are set by the server operator.")

# ------------------------------------------------------------ configuration
ui.section("Configuration")
with st.container(border=True):
    models, retrieval, limits = st.columns(3, gap="large")
    with models:
        rows = [("LLM provider", cfg["llm_provider"]), ("LLM model", cfg["llm_model"]),
                ("Embedding model", cfg["embedding_model"]), ("Embedding dimensions", cfg["embedding_dimensions"])]
        if cfg.get("aws_region"):
            rows.append(("AWS region (Bedrock)", cfg["aws_region"]))
        ui.kv_card("Models", rows, "psychology", plain=True,
                   note="Switch providers with USE_BEDROCK (true = Amazon Bedrock, false = OpenAI) in the server "
                        ".env file.")
    with retrieval:
        ui.kv_card("Retrieval", [("Top K", cfg["top_k"]), ("Chunk size (tokens)", cfg["chunk_size"]),
                                 ("Chunk overlap (tokens)", cfg["chunk_overlap"]),
                                 ("Retrieval threshold", cfg["retrieval_threshold"]), ("Reranker", cfg["reranker"])],
                   "manage_search", plain=True)
    with limits:
        rates = cfg.get("rate_limits") or {}
        rows = [("Max agent retries", cfg["agent_max_retries"]), ("Max graph hops", cfg["graph_max_hops"]),
                ("Text2Cypher", "Enabled" if cfg["text2cypher_enabled"] else "Disabled"),
                ("Max upload", f"{cfg['max_upload_size_mb']} MB")]
        rows += [(f"Rate limit · {name}", value) for name, value in rates.items()] if isinstance(rates, dict) else []
        ui.kv_card("Agent and limits", rows, "tune", plain=True)

# ----------------------------------------------------------------- features
obs = cfg.get("observability") or {}
features = {
    "OCR for scanned PDFs": cfg.get("ocr_enabled"),
    "Answer cache (Redis)": cfg.get("answer_cache_enabled"),
    "Sign in with Google": cfg.get("google_login_enabled"),
    "OpenTelemetry tracing": obs.get("tracing"),
    "Prometheus metrics (/metrics)": obs.get("metrics"),
    "LangSmith tracing": obs.get("langsmith"),
}
ui.section("Features")
with st.container(border=True):
    ui.chips([ui.chip(f"{label} · {'on' if on else 'off'}", "ok" if on else "neutral",
                      "check_circle" if on else "do_not_disturb_on") for label, on in features.items()])
