"""Single-use tokens for email verification and password reset (stored hashed in Redis, never logged)."""

from __future__ import annotations

import hashlib
import secrets
import uuid
from typing import Literal

from redis.exceptions import RedisError

from app.core.errors import RedisUnavailable
from app.db.redis import get_redis

Purpose = Literal["verify", "reset"]


def _key(purpose: Purpose, token: str) -> str:
    return f"auth:{purpose}:{hashlib.sha256(token.encode()).hexdigest()}"


async def issue(purpose: Purpose, user_id: uuid.UUID, ttl_seconds: int) -> str:
    token = secrets.token_urlsafe(32)
    try:
        await get_redis().set(_key(purpose, token), str(user_id), ex=ttl_seconds)
    except RedisError as exc:
        raise RedisUnavailable() from exc
    return token


async def consume(purpose: Purpose, token: str) -> uuid.UUID | None:
    """Return the user id and delete the token (single use); None if unknown or expired."""
    if not token or len(token) > 200:
        return None
    try:
        value = await get_redis().getdel(_key(purpose, token))
    except RedisError as exc:
        raise RedisUnavailable() from exc
    if value is None:
        return None
    try:
        return uuid.UUID(value.decode() if isinstance(value, bytes) else value)
    except ValueError:
        return None
