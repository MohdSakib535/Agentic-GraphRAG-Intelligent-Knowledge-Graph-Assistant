"""Per-workspace quotas: stored documents/datasets/bytes (PostgreSQL) and daily questions/LLM tokens (Redis).

Limits come from QUOTA_* settings; 0 disables a limit. Daily counters reset at 00:00 UTC. When Redis is
unreachable the daily checks follow RATE_LIMIT_FAIL_OPEN (closed by default), like the rate limiter.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from redis.exceptions import RedisError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import QuotaExceeded, RedisUnavailable
from app.core.logging import get_logger
from app.db.redis import get_redis
from app.models.dataset import Dataset
from app.models.document import Document

logger = get_logger(__name__)
_DAY_TTL = 2 * 86400


def _day_key(tenant_id: uuid.UUID | str, metric: str) -> str:
    return f"quota:{tenant_id}:{datetime.now(UTC):%Y%m%d}:{metric}"


async def _storage(db: AsyncSession, tenant_id: uuid.UUID) -> dict[str, int]:
    docs, doc_bytes = (await db.execute(select(func.count(Document.id), func.coalesce(func.sum(Document.size_bytes), 0))
                                        .where(Document.tenant_id == tenant_id))).one()
    sets, set_bytes = (await db.execute(select(func.count(Dataset.id), func.coalesce(func.sum(Dataset.size_bytes), 0))
                                        .where(Dataset.tenant_id == tenant_id))).one()
    return {"documents": int(docs), "datasets": int(sets), "bytes": int(doc_bytes) + int(set_bytes)}


async def check_upload(db: AsyncSession, settings: Settings, tenant_id: uuid.UUID, kind: str, size_bytes: int) -> None:
    used = await _storage(db, tenant_id)
    if kind == "document" and settings.quota_max_documents and used["documents"] >= settings.quota_max_documents:
        raise QuotaExceeded(f"Your workspace has reached its limit of {settings.quota_max_documents} documents",
                            details={"limit": settings.quota_max_documents, "used": used["documents"]})
    if kind == "dataset" and settings.quota_max_datasets and used["datasets"] >= settings.quota_max_datasets:
        raise QuotaExceeded(f"Your workspace has reached its limit of {settings.quota_max_datasets} datasets",
                            details={"limit": settings.quota_max_datasets, "used": used["datasets"]})
    limit = settings.quota_max_storage_mb * 1024 * 1024
    if limit and used["bytes"] + size_bytes > limit:
        raise QuotaExceeded(f"This upload would exceed your workspace storage limit of {settings.quota_max_storage_mb} MB",
                            details={"limit_mb": settings.quota_max_storage_mb, "used_mb": round(used["bytes"] / 2**20, 1)})


async def _get_counters(tenant_id: uuid.UUID) -> tuple[int, int]:
    questions, tokens = await get_redis().mget(_day_key(tenant_id, "questions"), _day_key(tenant_id, "tokens"))
    return int(questions or 0), int(tokens or 0)


async def consume_question(settings: Settings, tenant_id: uuid.UUID) -> None:
    """Count one chat / Chat-with-CSV question against today's quota (and refuse once tokens are exhausted)."""
    if not (settings.quota_daily_questions or settings.quota_daily_llm_tokens):
        return
    try:
        if settings.quota_daily_llm_tokens:
            _, tokens = await _get_counters(tenant_id)
            if tokens >= settings.quota_daily_llm_tokens:
                raise QuotaExceeded("Your workspace has used today's AI token allowance; it resets at 00:00 UTC",
                                    code="TOKEN_QUOTA_EXCEEDED", details={"limit": settings.quota_daily_llm_tokens})
        if settings.quota_daily_questions:
            key = _day_key(tenant_id, "questions")
            redis = get_redis()
            count = await redis.incr(key)
            if count == 1:
                await redis.expire(key, _DAY_TTL)
            if count > settings.quota_daily_questions:
                raise QuotaExceeded("Your workspace has used today's question allowance; it resets at 00:00 UTC",
                                    code="QUESTION_QUOTA_EXCEEDED", details={"limit": settings.quota_daily_questions})
    except RedisError as exc:
        if settings.rate_limit_fail_open:
            logger.warning("quota_check_unavailable_fail_open", extra={"error": type(exc).__name__})
            return
        raise RedisUnavailable() from exc


async def check_tokens(settings: Settings, tenant_id: uuid.UUID) -> None:
    """Refuse token-heavy work (e.g. evaluation runs) once today's token allowance is used up."""
    if not settings.quota_daily_llm_tokens:
        return
    try:
        _, tokens = await _get_counters(tenant_id)
    except RedisError as exc:
        if settings.rate_limit_fail_open:
            return
        raise RedisUnavailable() from exc
    if tokens >= settings.quota_daily_llm_tokens:
        raise QuotaExceeded("Your workspace has used today's AI token allowance; it resets at 00:00 UTC",
                            code="TOKEN_QUOTA_EXCEEDED", details={"limit": settings.quota_daily_llm_tokens})


async def add_tokens(tenant_id: uuid.UUID | str, tokens: int) -> None:
    if tokens <= 0:
        return
    key = _day_key(tenant_id, "tokens")
    try:
        redis = get_redis()
        await redis.incrby(key, int(tokens))
        await redis.expire(key, _DAY_TTL)
    except RedisError:
        logger.warning("quota_token_accounting_failed")


def add_tokens_sync(redis_url: str, tenant_id: uuid.UUID | str, tokens: int) -> None:
    """Token accounting from Celery workers (evaluation runs)."""
    if tokens <= 0:
        return
    import redis as redis_sync

    key = _day_key(tenant_id, "tokens")
    try:
        client = redis_sync.Redis.from_url(redis_url)
        client.incrby(key, int(tokens))
        client.expire(key, _DAY_TTL)
        client.close()
    except RedisError:
        logger.warning("quota_token_accounting_failed")


async def usage(db: AsyncSession, settings: Settings, tenant_id: uuid.UUID) -> dict[str, Any]:
    stored = await _storage(db, tenant_id)
    try:
        questions, tokens = await _get_counters(tenant_id)
    except RedisError:
        questions = tokens = -1  # unknown
    return {
        "documents": {"used": stored["documents"], "limit": settings.quota_max_documents},
        "datasets": {"used": stored["datasets"], "limit": settings.quota_max_datasets},
        "storage_mb": {"used": round(stored["bytes"] / 2**20, 1), "limit": settings.quota_max_storage_mb},
        "questions_today": {"used": questions, "limit": settings.quota_daily_questions},
        "llm_tokens_today": {"used": tokens, "limit": settings.quota_daily_llm_tokens},
        "resets": "00:00 UTC",
    }
