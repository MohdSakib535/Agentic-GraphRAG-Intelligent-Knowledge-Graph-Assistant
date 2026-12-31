"""Development-only demo workspace endpoints, called by the login page before anyone is signed in."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, status

from app.core.dependencies import ContainerDep, DBSession, RateLimit, SettingsDep
from app.core.errors import NotFoundError
from app.schemas.common import ERROR_RESPONSES
from app.services.demo_setup import DemoSetupService

router = APIRouter(prefix="/demo", tags=["Demo"], responses=ERROR_RESPONSES)


def _require_enabled(settings: SettingsDep) -> None:
    # 404 rather than 403: in production the feature should not be discoverable at all.
    if not settings.demo_setup_available:
        raise NotFoundError()


@router.get("", dependencies=[Depends(_require_enabled)], summary="Demo workspace status (development only)")
async def demo_status(db: DBSession, settings: SettingsDep, container: ContainerDep) -> dict[str, Any]:
    return await DemoSetupService(db, settings, container.cache).status()


@router.post("/setup", status_code=status.HTTP_202_ACCEPTED,
             dependencies=[Depends(_require_enabled), Depends(RateLimit("auth", per="ip"))],
             summary="Create the demo user and queue the sample documents (development only)")
async def demo_setup(db: DBSession, settings: SettingsDep, container: ContainerDep) -> dict[str, Any]:
    """Returns the demo credentials right away; the sample documents keep processing in the worker."""
    return await DemoSetupService(db, settings, container.cache).setup()
