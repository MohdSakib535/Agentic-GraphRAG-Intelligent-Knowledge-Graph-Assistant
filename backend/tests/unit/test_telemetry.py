"""Agent tracing emits one span per LangGraph node, with no question text or tenant data."""

from __future__ import annotations

from contextlib import asynccontextmanager

import pytest
from agent_helpers import ask
from fastapi import FastAPI
from fastapi.testclient import TestClient
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from app.core.config import Settings
from app.core.telemetry import setup_tracing

QUESTION = "Who manages Project Alpha?"


async def test_agent_nodes_are_traced_without_sensitive_attributes(container) -> None:
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    trace.set_tracer_provider(provider)
    await ask(container, QUESTION)
    spans = exporter.get_finished_spans()
    names = {s.name for s in spans}
    assert {"agent.analyze_query", "agent.generate_answer"} <= names, names
    for s in spans:
        values = " ".join(str(v) for v in (s.attributes or {}).values())
        assert "Project Alpha" not in values and "Who manages" not in values


def test_tracing_is_opt_in() -> None:
    assert setup_tracing(Settings(otel_enabled=False)) is False


def test_fastapi_adds_no_exporter_of_its_own(monkeypatch: pytest.MonkeyPatch) -> None:
    """docker-compose always sets the OTLP endpoint. FastAPI must not start exporting because of it."""
    from app.main import create_app

    @asynccontextmanager
    async def no_services(_: FastAPI):  # start-up without PostgreSQL, Neo4j and Redis
        yield

    exporters: list[str] = []
    for path in ("trace_exporter.OTLPSpanExporter", "metric_exporter.OTLPMetricExporter", "_log_exporter.OTLPLogExporter"):
        monkeypatch.setattr(f"opentelemetry.exporter.otlp.proto.http.{path}", lambda *_, path=path, **__: exporters.append(path))
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://127.0.0.1:9")
    app = create_app(Settings(environment="test", otel_enabled=False))
    app.router.lifespan_context = no_services
    with TestClient(app):
        assert exporters == []
