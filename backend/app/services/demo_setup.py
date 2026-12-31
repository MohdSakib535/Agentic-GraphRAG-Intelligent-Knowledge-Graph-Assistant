"""One-click demo workspace: the demo user plus the sample corpus, for the login page's "Try the demo" button.

Development only (``Settings.demo_setup_available``): the endpoints run before login and hand out an admin
password, so they are switched off in production. The user is created right away; the sample documents go
through the normal upload path (ingestion job -> Celery worker), so the caller can log in while they process.
Re-running is safe: an existing user and documents already in the workspace are kept.
"""

from __future__ import annotations

import asyncio
import os
import uuid
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import ConflictError
from app.core.logging import get_logger
from app.core.security import hash_password
from app.db.redis import TenantCache
from app.ingestion.loader import validate_upload
from app.models.document import Document, DocumentStatus
from app.models.tenant import Tenant
from app.models.user import User
from app.services.audit import record_audit
from app.services.document_service import DocumentService

logger = get_logger(__name__)

DEMO_EMAIL = os.getenv("DEMO_EMAIL", "demo@techcorp.com")
DEMO_PASSWORD = os.getenv("DEMO_PASSWORD", "DemoPassw0rd")
DATA = Path(__file__).resolve().parents[2] / "data"
SAMPLES = DATA / "samples"


class DemoSetupService:
    def __init__(self, db: AsyncSession, settings: Settings, cache: TenantCache | None = None) -> None:
        self.db = db
        self.settings = settings
        self.cache = cache

    async def _demo_user(self) -> User | None:
        return (await self.db.execute(select(User).where(User.email == DEMO_EMAIL))).scalar_one_or_none()

    async def _ensure_user(self) -> User:
        user = await self._demo_user()
        if user is not None:
            return user
        tenant = Tenant(name="TechCorp Demo", slug=f"techcorp-demo-{uuid.uuid4().hex[:6]}")
        self.db.add(tenant)
        await self.db.flush()
        user = User(tenant_id=tenant.id, email=DEMO_EMAIL, full_name="Demo User",
                    password_hash=hash_password(DEMO_PASSWORD), role="admin", email_verified=True)
        self.db.add(user)
        try:
            await self.db.commit()
        except IntegrityError:  # a second click created it at the same moment
            await self.db.rollback()
            user = await self._demo_user()
            if user is None:
                raise
            return user
        record_audit(self.db, "demo.user_created", tenant_id=tenant.id, user_id=user.id, resource_type="user",
                     resource_id=str(user.id), details={})
        await self.db.commit()
        logger.info("demo_user_created")
        return user

    async def _queue_samples(self, user: User) -> int:
        existing = set((await self.db.execute(
            select(Document.checksum).where(Document.tenant_id == user.tenant_id))).scalars())
        documents = DocumentService(self.db, self.settings, self.cache)
        queued = 0
        for path in sorted(SAMPLES.iterdir()):
            data = await asyncio.to_thread(path.read_bytes)
            validated = validate_upload(path.name, None, data, self.settings.max_upload_bytes)
            if validated.checksum in existing:
                continue
            try:
                await documents.upload(user.tenant_id, user.id, validated)
            except (ConflictError, IntegrityError):  # queued by a concurrent click
                await self.db.rollback()
                continue
            queued += 1
        return queued

    async def setup(self) -> dict[str, Any]:
        user = await self._ensure_user()
        queued = await self._queue_samples(user)
        from app.scripts.seed_demo import seed_datasets  # sync and quick: profiles the sample CSVs

        await asyncio.to_thread(seed_datasets, self.settings, user.tenant_id, user.id)
        if self.cache is not None:
            await self.cache.invalidate_tenant(str(user.tenant_id))
        return {**await self.status(), "queued_documents": queued}

    async def status(self) -> dict[str, Any]:
        user = await self._demo_user()
        if user is None:
            return {"ready": False, "email": None, "password": None, "documents": {}}
        counts = dict((await self.db.execute(
            select(Document.status, func.count()).where(Document.tenant_id == user.tenant_id)
            .group_by(Document.status))).all())
        docs = {str(getattr(k, "value", k)): v for k, v in counts.items()}
        done = docs.get(DocumentStatus.COMPLETED.value, 0)
        return {"ready": True, "email": DEMO_EMAIL, "password": DEMO_PASSWORD,
                "documents": {"total": sum(docs.values()), "completed": done,
                              "failed": docs.get(DocumentStatus.FAILED.value, 0)}}
