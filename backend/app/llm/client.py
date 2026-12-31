"""Provider-neutral chat model wrapper (OpenAI-compatible or Amazon Bedrock, chosen by configuration).

* Structured output is requested via JSON schema and then **re-validated** with
  Pydantic - LLM JSON is never trusted blindly.
* Every call has a timeout and bounded retries.
* Token usage is accumulated into a request-scoped context variable so that the
  chat API and the evaluation harness can report it.
"""

from __future__ import annotations

import asyncio
import contextvars
import json
import time
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, field
from typing import Any, TypeVar

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from pydantic import BaseModel, ValidationError

from app.core.config import Settings
from app.core.errors import AppError, LLMOutputError, LLMTimeoutError, LLMUnavailable
from app.core.logging import get_logger

logger = get_logger(__name__)

TModel = TypeVar("TModel", bound=BaseModel)


@dataclass
class UsageTracker:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    calls: int = 0
    latency_ms: float = 0.0
    by_task: dict[str, int] = field(default_factory=dict)

    def add(self, task: str, usage: dict[str, Any] | None, latency_ms: float) -> None:
        self.calls += 1
        self.latency_ms += latency_ms
        if usage:
            prompt = int(usage.get("input_tokens") or usage.get("prompt_tokens") or 0)
            completion = int(usage.get("output_tokens") or usage.get("completion_tokens") or 0)
            self.prompt_tokens += prompt
            self.completion_tokens += completion
            self.by_task[task] = self.by_task.get(task, 0) + prompt + completion

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens

    def as_dict(self) -> dict[str, int]:
        return {
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
            "llm_calls": self.calls,
            "llm_latency_ms": int(self.latency_ms),
        }


_usage_ctx: contextvars.ContextVar[UsageTracker | None] = contextvars.ContextVar("llm_usage", default=None)


def start_usage_tracking() -> UsageTracker:
    tracker = UsageTracker()
    _usage_ctx.set(tracker)
    return tracker


def current_usage() -> UsageTracker | None:
    return _usage_ctx.get()


def _record(task: str, message: Any, started: float) -> None:
    tracker = _usage_ctx.get()
    if tracker is None:
        return
    usage = getattr(message, "usage_metadata", None) if message is not None else None
    tracker.add(task, usage, (time.perf_counter() - started) * 1000)


def to_messages(system: str, user: str, history: Sequence[BaseMessage] = ()) -> list[BaseMessage]:
    return [SystemMessage(content=system), *history, HumanMessage(content=user)]


def _parse_structured(schema: type[TModel], raw: AIMessage | None, parsed: Any) -> TModel:
    if isinstance(parsed, schema):
        return schema.model_validate(parsed.model_dump())
    if isinstance(parsed, dict):
        return schema.model_validate(parsed)
    text = message_text(raw).strip()
    if text:
        if text.startswith("```"):
            text = text.strip("`")
            text = text[text.find("{") :]
        return schema.model_validate(json.loads(text))
    raise LLMOutputError("Structured output missing from model response")


def message_text(message: Any) -> str:
    """Plain text of a (chunk) message. Bedrock returns content blocks (e.g. reasoning + text), OpenAI a string."""
    if message is None:
        return ""
    content = getattr(message, "content", message)
    if isinstance(content, str):
        return content
    parts: list[str] = []
    for block in content or []:
        if isinstance(block, str):
            parts.append(block)
        elif isinstance(block, dict) and block.get("type") == "text":
            parts.append(str(block.get("text") or ""))
    return "".join(parts)


def bedrock_client_kwargs(settings: Settings) -> dict[str, Any]:
    """Shared Bedrock connection settings (region, endpoint, timeouts/retries, API key)."""
    from botocore.config import Config

    kwargs: dict[str, Any] = {
        "region_name": settings.aws_region,
        "config": Config(read_timeout=settings.llm_timeout_seconds, connect_timeout=10,
                         retries={"max_attempts": settings.llm_max_retries + 1, "mode": "standard"}),
    }
    if settings.bedrock_endpoint_url:
        kwargs["endpoint_url"] = settings.bedrock_endpoint_url
    if settings.bedrock_api_key and settings.bedrock_api_key.get_secret_value():
        # langchain-aws exports it as AWS_BEARER_TOKEN_BEDROCK, which botocore sends as a bearer token.
        kwargs["api_key"] = settings.bedrock_api_key
    return kwargs


def build_chat_model(settings: Settings) -> Any:
    if settings.resolved_llm_provider == "bedrock":
        from langchain_aws import ChatBedrockConverse

        extra: dict[str, Any] = {}
        if settings.bedrock_temperature is not None:
            extra["temperature"] = settings.bedrock_temperature
        return ChatBedrockConverse(model=settings.bedrock_llm_model, max_tokens=settings.bedrock_max_tokens,
                                   **bedrock_client_kwargs(settings), **extra)
    from langchain_openai import ChatOpenAI

    api_key = settings.openai_api_key.get_secret_value() if settings.openai_api_key else None
    openai_extra: dict[str, Any] = {}
    if settings.llm_temperature is not None:
        openai_extra["temperature"] = settings.llm_temperature
    return ChatOpenAI(
        model=settings.llm_model,
        api_key=api_key,
        base_url=settings.openai_base_url,
        timeout=settings.llm_timeout_seconds,
        max_retries=settings.llm_max_retries,
        stream_usage=True,
        **openai_extra,
    )


def _llm_failure(task: str, exc: Exception) -> AppError:
    """Map any provider/client exception to a typed error that agent nodes handle with a fallback."""
    if isinstance(exc, AppError):
        return exc
    logger.warning("llm_call_failed", extra={"task": task, "error": type(exc).__name__})
    if isinstance(exc, (ValidationError, json.JSONDecodeError, ValueError)):
        return LLMOutputError()
    return LLMUnavailable()


class LLMClient:
    """Thin, testable wrapper around a LangChain chat model (OpenAI-compatible or Bedrock)."""

    def __init__(self, settings: Settings, model: Any | None = None) -> None:
        self.settings = settings
        self.provider = settings.resolved_llm_provider
        self.model = model if model is not None else build_chat_model(settings)
        self._semaphore: asyncio.Semaphore | None = None

    def _sem(self) -> asyncio.Semaphore:
        if self._semaphore is None:
            self._semaphore = asyncio.Semaphore(self.settings.llm_max_concurrency)
        return self._semaphore

    def _structured_runnable(self, schema: type[BaseModel]) -> Any:
        if self.provider == "bedrock":
            # Native Bedrock structured output by default: newer Claude models reject forced tool choice.
            return self.model.with_structured_output(schema, method=self.settings.bedrock_structured_output,
                                                     include_raw=True)
        return self.model.with_structured_output(schema, method="json_schema", include_raw=True, strict=False)

    # ----------------------------------------------------------------- async
    async def astructured(self, schema: type[TModel], messages: list[BaseMessage], *, task: str) -> TModel:
        started = time.perf_counter()
        runnable = self._structured_runnable(schema)
        try:
            async with self._sem():
                result = await asyncio.wait_for(runnable.ainvoke(messages), self.settings.llm_timeout_seconds)
        except TimeoutError as exc:
            logger.warning("llm_timeout", extra={"task": task})
            raise LLMTimeoutError() from exc
        except Exception as exc:  # provider/API/parsing failures must degrade gracefully, never crash a turn
            raise _llm_failure(task, exc) from exc
        raw = result.get("raw") if isinstance(result, dict) else None
        _record(task, raw, started)
        try:
            parsed = result.get("parsed") if isinstance(result, dict) else result
            return _parse_structured(schema, raw, parsed)
        except (ValidationError, json.JSONDecodeError, LLMOutputError) as exc:
            logger.warning("llm_malformed_output", extra={"task": task, "error": type(exc).__name__})
            raise LLMOutputError() from exc

    async def atext(self, messages: list[BaseMessage], *, task: str) -> str:
        started = time.perf_counter()
        try:
            async with self._sem():
                message = await asyncio.wait_for(self.model.ainvoke(messages), self.settings.llm_timeout_seconds)
        except TimeoutError as exc:
            raise LLMTimeoutError() from exc
        except Exception as exc:
            raise _llm_failure(task, exc) from exc
        _record(task, message, started)
        return message_text(message)

    async def astream_text(self, messages: list[BaseMessage], *, task: str) -> AsyncIterator[str]:
        started = time.perf_counter()
        final: Any = None
        async with self._sem():
            stream = self.model.astream(messages)
            while True:
                try:
                    chunk = await asyncio.wait_for(anext(stream), self.settings.llm_timeout_seconds)
                except StopAsyncIteration:
                    break
                except TimeoutError as exc:
                    raise LLMTimeoutError() from exc
                except Exception as exc:
                    raise _llm_failure(task, exc) from exc
                final = chunk if final is None else final + chunk
                text = message_text(chunk)
                if text:
                    yield text
        _record(task, final, started)

    # ------------------------------------------------------------------ sync
    def structured(self, schema: type[TModel], messages: list[BaseMessage], *, task: str) -> TModel:
        started = time.perf_counter()
        runnable = self._structured_runnable(schema)
        try:
            result = runnable.invoke(messages)
        except TimeoutError as exc:
            raise LLMTimeoutError() from exc
        except Exception as exc:
            raise _llm_failure(task, exc) from exc
        raw = result.get("raw") if isinstance(result, dict) else None
        _record(task, raw, started)
        try:
            parsed = result.get("parsed") if isinstance(result, dict) else result
            return _parse_structured(schema, raw, parsed)
        except (ValidationError, json.JSONDecodeError, LLMOutputError) as exc:
            logger.warning("llm_malformed_output", extra={"task": task, "error": type(exc).__name__})
            raise LLMOutputError() from exc


def build_llm_client(settings: Settings) -> LLMClient | None:
    """Return an LLM client, or ``None`` when running with the heuristic provider."""
    if not settings.uses_llm:
        return None
    return LLMClient(settings)
