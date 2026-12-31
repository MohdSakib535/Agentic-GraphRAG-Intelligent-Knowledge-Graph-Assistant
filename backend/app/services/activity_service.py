"""The activity log of a workspace: the audit trail (``app/services/audit.py``) in words an admin can read."""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit import AuditLog
from app.models.connector import Connector
from app.models.dataset import Dataset
from app.models.document import Document
from app.models.user import User
from app.schemas.activity import ActivityCategory, ActivityOut, ActivityUser


@dataclass(frozen=True)
class _Event:
    label: str
    warning: bool = False


_EVENTS: dict[str, _Event] = {
    "auth.login": _Event("Signed in"),
    "auth.logout": _Event("Signed out"),
    "auth.register": _Event("Joined the workspace"),
    "auth.google_linked": _Event("Linked a Google account"),
    "auth.password_reset_requested": _Event("Asked for a new password"),
    "auth.password_reset": _Event("Set a new password"),
    "auth.refresh_token_reuse": _Event("An old session was used again, so it was ended", warning=True),
    "auth.user_created": _Event("Added a user"),
    "auth.user_updated": _Event("Changed a user"),
    "tenant.sso_domain_claimed": _Event("Turned on Google sign-in for a domain"),
    "tenant.sso_domain_released": _Event("Turned off Google sign-in for the domain"),
    "demo.user_created": _Event("Created the demo user"),
    "document.upload": _Event("Uploaded a document"),
    "document.download": _Event("Downloaded a document"),
    "document.reprocess": _Event("Processed a document again"),
    "document.access_changed": _Event("Changed who can see a document"),
    "document.delete": _Event("Deleted a document"),
    "dataset.upload": _Event("Uploaded a CSV file"),
    "dataset.delete": _Event("Deleted a CSV file"),
    "connector.create": _Event("Connected a source"),
    "connector.delete": _Event("Removed a connected source"),
    "graph.entity.update": _Event("Edited a graph entry"),
    "graph.entity.merge": _Event("Merged graph entries"),
    "graph.entity.delete": _Event("Deleted a graph entry"),
    "graph.relationship.add": _Event("Added a relationship"),
    "graph.relationship.delete": _Event("Deleted a relationship"),
    "chat.feedback": _Event("Rated an answer"),
}
# First part of an action -> category. "account" also holds whatever is not listed here.
_PREFIXES: dict[ActivityCategory, tuple[str, ...]] = {
    "account": ("auth.", "tenant.", "demo."),
    "documents": ("document.",),
    "datasets": ("dataset.",),
    "connectors": ("connector.",),
    "graph": ("graph.",),
    "feedback": ("chat.",),
}
# Where to look up the current name of a thing that an entry only knows by its id.
_NAMES: dict[str, tuple[Any, Any]] = {
    "document": (Document, Document.filename), "dataset": (Dataset, Dataset.name),
    "connector": (Connector, Connector.name), "user": (User, User.email),
}


def category_of(action: str) -> ActivityCategory:
    return next((c for c, prefixes in _PREFIXES.items() if action.startswith(prefixes)), "account")


def _event(action: str) -> _Event:
    return _EVENTS.get(action) or _Event(action.replace(".", " ").replace("_", " ").capitalize())


def _uuid(value: str | None) -> uuid.UUID | None:
    try:
        return uuid.UUID(value) if value else None
    except ValueError:
        return None


class ActivityService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def list(self, tenant_id: uuid.UUID, *, category: ActivityCategory | None = None,
                   user_id: uuid.UUID | None = None, since: datetime | None = None, limit: int = 50,
                   offset: int = 0) -> tuple[list[ActivityOut], int]:
        """Newest first. Everything is limited to ``tenant_id``, the looked-up names as well."""
        where: list[ColumnElement[bool]] = [AuditLog.tenant_id == tenant_id]
        if category is not None:
            where.append(or_(*(AuditLog.action.startswith(p, autoescape=True) for p in _PREFIXES[category])))
        if user_id is not None:
            where.append(AuditLog.user_id == user_id)
        if since is not None:
            where.append(AuditLog.created_at >= since)
        total = (await self.db.execute(select(func.count()).select_from(AuditLog).where(*where))).scalar_one()
        rows = (await self.db.execute(
            select(AuditLog, User).outerjoin(User, (User.id == AuditLog.user_id) & (User.tenant_id == tenant_id))
            .where(*where).order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(limit).offset(offset)
        )).tuples().all()
        names = await self._names(tenant_id, [entry for entry, _ in rows])
        return [self._out(entry, user, names) for entry, user in rows], int(total)

    async def _names(self, tenant_id: uuid.UUID, entries: Sequence[AuditLog]) -> dict[str, str]:
        wanted: dict[str, set[uuid.UUID]] = defaultdict(set)
        for entry in entries:
            key = _uuid(entry.resource_id)
            if entry.resource_type in _NAMES and key is not None:
                wanted[entry.resource_type].add(key)
        names: dict[str, str] = {}
        for kind, ids in wanted.items():
            model, column = _NAMES[kind]
            rows = await self.db.execute(select(model.id, column).where(model.tenant_id == tenant_id, model.id.in_(ids)))
            names.update({str(key): name for key, name in rows.all()})
        return names

    @staticmethod
    def _out(entry: AuditLog, user: User | None, names: dict[str, str]) -> ActivityOut:
        details = dict(entry.details or {})
        event = _event(entry.action)
        # The name at that time comes first: a deleted file is only known by the name in the entry.
        subject = details.get("filename") or details.get("name") or details.get("domain") or names.get(entry.resource_id or "")
        if entry.user_id is not None and entry.resource_id == str(entry.user_id):
            subject = None  # "ada@acme.example joined the workspace: ada@acme.example"
        if entry.action == "chat.feedback":
            subject = {1: "Helpful", -1: "Not helpful"}.get(details.get("rating", 0))
        return ActivityOut(
            id=entry.id, created_at=entry.created_at, action=entry.action, category=category_of(entry.action),
            label=event.label, warning=event.warning, subject=subject, details=details,
            user=ActivityUser(id=user.id, email=user.email, full_name=user.full_name) if user else None,
        )
