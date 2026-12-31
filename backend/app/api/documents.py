"""Document upload and management. Processing happens asynchronously in Celery."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Path, Query, Response, UploadFile, status
from fastapi.responses import FileResponse

from app.core.access import use_scope
from app.core.dependencies import (
    AccessScopeDep,
    AdminDep,
    ContainerDep,
    CurrentUserDep,
    DBSession,
    RateLimit,
    SettingsDep,
)
from app.core.errors import NotFoundError, ValidationFailed
from app.ingestion.loader import read_limited, validate_upload
from app.schemas.common import ERROR_RESPONSES, Page
from app.schemas.document import (
    DocumentAccessUpdate,
    DocumentDetail,
    DocumentOut,
    DocumentStats,
    DocumentStatusOut,
    JobOut,
    PageImageRequest,
    PassageOut,
    UploadResponse,
)
from app.services import quotas
from app.services.document_service import DocumentService

router = APIRouter(prefix="/documents", tags=["Documents"], responses=ERROR_RESPONSES)
MEDIA_TYPES = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "txt": "text/plain; charset=utf-8",
    "md": "text/markdown; charset=utf-8",
}


def _parse_groups(raw: str | None) -> list[str]:
    return [g.strip() for g in (raw or "").split(",") if g.strip()]


@router.post("/upload", response_model=UploadResponse, status_code=status.HTTP_202_ACCEPTED,
             dependencies=[Depends(RateLimit("upload"))], summary="Upload a document for ingestion")
async def upload_document(
    user: CurrentUserDep, db: DBSession, settings: SettingsDep, container: ContainerDep,
    file: Annotated[UploadFile, File(description="PDF, DOCX, TXT or MD file")],
    access_groups: Annotated[str | None, Form(description="Comma-separated groups allowed to see it (empty = everyone)")] = None,
) -> UploadResponse:
    """Validates and stores the file, records metadata, creates an ingestion job and queues it.

    Returns **202 Accepted** immediately; poll `GET /documents/{id}/status` for progress. Non-admins may only
    restrict a document to groups they belong to (so they cannot lock themselves out).
    """
    groups = _parse_groups(access_groups)
    if groups and not user.is_admin and not set(groups) <= set(user.groups):
        raise ValidationFailed("You can only restrict documents to groups you belong to", code="INVALID_ACCESS_GROUPS")
    data = read_limited(file.file, settings.max_upload_bytes)
    validated = validate_upload(file.filename, file.content_type, data, settings.max_upload_bytes)
    await quotas.check_upload(db, settings, user.tenant_id, "document", validated.size)
    document, job = await DocumentService(db, settings, container.cache).upload(user.tenant_id, user.id, validated, groups)
    return UploadResponse(document=DocumentOut.model_validate(document), job=JobOut.model_validate(job))


@router.get("", response_model=Page[DocumentOut], summary="List documents I can access")
async def list_documents(
    user: CurrentUserDep, scope: AccessScopeDep, db: DBSession, settings: SettingsDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 50, offset: Annotated[int, Query(ge=0)] = 0,
    status_filter: Annotated[str | None, Query(alias="status", pattern="(?i)^(pending|processing|completed|failed)$")] = None,
) -> Page[DocumentOut]:
    items, total = await DocumentService(db, settings).list(user.tenant_id, limit, offset, status_filter, scope)
    return Page(items=[DocumentOut.model_validate(d) for d in items], total=total, limit=limit, offset=offset)


@router.get("/stats", response_model=DocumentStats, summary="Document counts by status")
async def document_stats(user: CurrentUserDep, scope: AccessScopeDep, db: DBSession, settings: SettingsDep) -> DocumentStats:
    return DocumentStats(**await DocumentService(db, settings).stats(user.tenant_id, scope))


@router.get("/{document_id}", response_model=DocumentDetail, summary="Get document metadata")
async def get_document(document_id: uuid.UUID, user: CurrentUserDep, scope: AccessScopeDep, db: DBSession,
                       settings: SettingsDep) -> DocumentDetail:
    service = DocumentService(db, settings)
    document = await service.get(user.tenant_id, document_id, scope)
    job = await service.latest_job(user.tenant_id, document_id)
    detail = DocumentDetail.model_validate(document)
    detail.latest_job = JobOut.model_validate(job) if job else None
    return detail


@router.get("/{document_id}/status", response_model=DocumentStatusOut, summary="Ingestion status and progress")
async def document_status(document_id: uuid.UUID, user: CurrentUserDep, scope: AccessScopeDep, db: DBSession,
                          settings: SettingsDep) -> DocumentStatusOut:
    service = DocumentService(db, settings)
    document = await service.get(user.tenant_id, document_id, scope)
    job = await service.latest_job(user.tenant_id, document_id)
    return DocumentStatusOut(document_id=document.id, status=document.status,
                             job=JobOut.model_validate(job) if job else None)


@router.get("/{document_id}/file", summary="Download the original file", response_class=FileResponse,
            dependencies=[Depends(RateLimit("default"))],
            responses={200: {"content": {"application/octet-stream": {}}, "description": "The file as it was uploaded"}})
async def download_document(document_id: uuid.UUID, user: CurrentUserDep, scope: AccessScopeDep, db: DBSession,
                            settings: SettingsDep) -> FileResponse:
    """Anyone who can see the document can download it. Always sent as an attachment, and recorded in the activity log."""
    document, path = await DocumentService(db, settings).download(user.tenant_id, user.id, document_id, scope)
    return FileResponse(path, filename=document.filename,
                        media_type=MEDIA_TYPES.get(document.file_type, "application/octet-stream"))


@router.post("/{document_id}/pages/{page}/image", summary="A PDF page as a picture, with cited sentences marked",
             response_class=Response, dependencies=[Depends(RateLimit("default"))],
             responses={200: {"content": {"image/png": {}}, "description":
                              "PNG. `X-Page-Count`: pages in the document; `X-Passage-Marked`: whether a sentence was found"}})
async def document_page_image(document_id: uuid.UUID, page: Annotated[int, Path(ge=1, le=100_000)],
                              body: PageImageRequest, user: CurrentUserDep, scope: AccessScopeDep, db: DBSession,
                              settings: SettingsDep, container: ContainerDep) -> Response:
    """The sentences to mark travel in the body, so that document text never ends up in an address or an access log.
    The stored file is not changed."""
    document, path = await DocumentService(db, settings).original(user.tenant_id, document_id, scope)
    if document.file_type != "pdf":
        raise ValidationFailed("Only PDF documents have pages to show", code="NOT_A_PDF")
    picture = await container.pages.draw(path, page, body.highlight, body.width)
    return Response(picture.png, media_type="image/png",
                    headers={"X-Page-Count": str(picture.page_count), "X-Passage-Marked": str(picture.marked).lower()})


@router.get("/{document_id}/passage", response_model=PassageOut, summary="One indexed passage of a document")
async def document_passage(document_id: uuid.UUID, user: CurrentUserDep, scope: AccessScopeDep, db: DBSession,
                           settings: SettingsDep, container: ContainerDep,
                           chunk_id: Annotated[str | None, Query(max_length=80, description="As given in a citation; "
                                                                 "omit for the first passage")] = None) -> PassageOut:
    """The text a citation points at, for documents without pages (Word, text, Markdown)."""
    await DocumentService(db, settings).get(user.tenant_id, document_id, scope)
    with use_scope(scope):
        row = await container.reader.passage(user.tenant, str(document_id), chunk_id)
    if row is None:
        raise NotFoundError("This passage is no longer in the document. It may have been processed again since",
                            code="PASSAGE_NOT_FOUND")
    return PassageOut.model_validate(row)


@router.put("/{document_id}/access", response_model=DocumentOut, summary="Set document access groups (admin)")
async def set_document_access(document_id: uuid.UUID, body: DocumentAccessUpdate, admin: AdminDep, db: DBSession,
                              settings: SettingsDep, container: ContainerDep) -> DocumentOut:
    """Empty list = visible to the whole tenant. Takes effect immediately for search, graph and chat."""
    document = await DocumentService(db, settings, container.cache).set_access(
        admin.tenant_id, admin.id, document_id, body.access_groups)
    return DocumentOut.model_validate(document)


@router.post("/{document_id}/reprocess", response_model=JobOut, status_code=status.HTTP_202_ACCEPTED,
             dependencies=[Depends(RateLimit("upload"))], summary="Re-run ingestion for a document")
async def reprocess_document(document_id: uuid.UUID, user: CurrentUserDep, scope: AccessScopeDep, db: DBSession,
                             settings: SettingsDep) -> JobOut:
    job = await DocumentService(db, settings).reprocess(user.tenant_id, user.id, document_id, scope,
                                                       is_admin=user.is_admin)
    return JobOut.model_validate(job)


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete a document")
async def delete_document(document_id: uuid.UUID, user: CurrentUserDep, scope: AccessScopeDep, db: DBSession,
                          settings: SettingsDep, container: ContainerDep) -> None:
    """Deletes the document, its chunks and embeddings, and prunes graph entities/relationships
    that were only supported by this document."""
    await DocumentService(db, settings, container.cache).delete(user.tenant_id, user.id, document_id, scope,
                                                              is_admin=user.is_admin)
