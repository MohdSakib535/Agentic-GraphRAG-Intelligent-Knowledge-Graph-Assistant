"""Activity log: who did what in the workspace, and when (admin only)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import AwareDatetime

from app.core.dependencies import AdminDep, DBSession
from app.schemas.activity import ActivityCategory, ActivityOut
from app.schemas.common import ERROR_RESPONSES, Page
from app.services.activity_service import ActivityService

router = APIRouter(prefix="/activity", tags=["Activity"], responses=ERROR_RESPONSES)


@router.get("", response_model=Page[ActivityOut], summary="Activity log of my workspace (admin)")
async def list_activity(
    admin: AdminDep, db: DBSession,
    category: Annotated[ActivityCategory | None, Query(description="Only this kind of activity")] = None,
    user_id: Annotated[uuid.UUID | None, Query(description="Only what this user did")] = None,
    since: Annotated[AwareDatetime | None, Query(description="Only from this moment on (ISO 8601 with a time zone)")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50, offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
) -> Page[ActivityOut]:
    """Sign-ins, uploads, downloads, deletions, user changes and graph edits, newest first. Questions and answers are
    private to the person who asked and are not part of the log."""
    items, total = await ActivityService(db).list(admin.tenant_id, category=category, user_id=user_id, since=since,
                                                  limit=limit, offset=offset)
    return Page(items=items, total=total, limit=limit, offset=offset)
