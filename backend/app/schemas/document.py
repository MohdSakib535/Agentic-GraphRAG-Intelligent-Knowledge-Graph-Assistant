from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any

from pydantic import BaseModel, Field, StringConstraints

from app.schemas.common import ORMModel


class JobOut(ORMModel):
    id: uuid.UUID
    document_id: uuid.UUID
    status: str
    stage: str
    progress: int
    attempts: int
    error_code: str | None
    error_message: str | None
    stats: dict[str, Any]
    stage_history: list[Any]
    started_at: datetime | None
    finished_at: datetime | None
    created_at: datetime


class DocumentOut(ORMModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    filename: str
    file_type: str
    size_bytes: int
    checksum: str
    uploaded_by: uuid.UUID | None = None
    connector_id: uuid.UUID | None = None
    status: str
    title: str | None
    page_count: int | None
    chunk_count: int
    entity_count: int
    relationship_count: int
    error_message: str | None
    metadata: dict[str, Any] = Field(validation_alias="metadata_")
    access_groups: list[str] = Field(default_factory=list)
    source: str = "upload"
    created_at: datetime
    updated_at: datetime


class DocumentDetail(DocumentOut):
    latest_job: JobOut | None = None


class DocumentStatusOut(ORMModel):
    document_id: uuid.UUID
    status: str
    job: JobOut | None


class UploadResponse(ORMModel):
    document: DocumentOut
    job: JobOut


class DocumentStats(ORMModel):
    total_documents: int
    processed_documents: int
    processing_documents: int
    failed_documents: int
    pending_documents: int
    total_chunks: int


class PageImageRequest(BaseModel):
    highlight: list[Annotated[str, StringConstraints(max_length=1000)]] = Field(
        default_factory=list, max_length=5, description="Sentences or names to mark on the page")
    width: int = Field(default=1100, ge=400, le=1600, description="Width of the picture in pixels")


class PassageOut(BaseModel):
    """One indexed passage. ``previous_id`` / ``next_id`` lead through the document."""

    chunk_id: str
    document_id: str
    source_filename: str | None = None
    page_number: int | None = None
    section: str | None = None
    content_type: str = "text"  # text | table
    text: str
    previous_id: str | None = None
    next_id: str | None = None


class DocumentAccessUpdate(ORMModel):
    access_groups: list[str] = Field(default_factory=list, max_length=20,
                                     description="Groups allowed to see the document; empty = whole tenant")
