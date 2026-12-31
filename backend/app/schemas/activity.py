from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

ActivityCategory = Literal["account", "documents", "datasets", "connectors", "graph", "feedback"]


class ActivityUser(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str | None = None


class ActivityOut(BaseModel):
    id: uuid.UUID
    created_at: datetime
    action: str = Field(description="Stable name of the event, e.g. `document.upload`")
    category: ActivityCategory
    label: str = Field(description="The event in plain words, e.g. `Uploaded a document`")
    subject: str | None = Field(default=None, description="What it was about: a file name, an email address, ...")
    warning: bool = Field(default=False, description="Worth a look, e.g. a stolen session")
    user: ActivityUser | None = Field(default=None, description="Empty when the user no longer exists")
    details: dict[str, Any] = Field(default_factory=dict)
