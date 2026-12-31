from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import ORMModel


class ChatRequest(BaseModel):
    conversation_id: uuid.UUID | None = Field(
        default=None, description="Existing conversation id; omit to start a new conversation"
    )
    message: str = Field(min_length=1, max_length=4000)
    document_ids: list[uuid.UUID] | None = Field(
        default=None, max_length=50, description="Answer only from these documents; omit to use every document"
    )
    language: Literal["auto", "en", "hi", "hinglish"] = Field(
        default="auto", description="Language of the answer; `auto` answers in the language of the question"
    )

    model_config = ConfigDict(json_schema_extra={"example": {"message": "Which projects use Kafka?"}})


class Citation(BaseModel):
    index: int
    chunk_id: str | None = None
    document_id: str | None = None
    source_filename: str | None = None
    page_number: int | None = None
    section: str | None = None
    snippet: str | None = None
    quotes: list[str] = Field(default_factory=list, description="The sentences of the passage that the answer rests on")
    kind: str = "chunk"  # chunk | graph


class ChatDocument(BaseModel):
    id: str
    filename: str


class TraceStep(BaseModel):
    step: str
    status: str = "done"
    detail: dict[str, Any] = Field(default_factory=dict)
    latency_ms: int | None = None


class ChatResponse(BaseModel):
    conversation_id: uuid.UUID
    message_id: uuid.UUID
    answer: str
    sources: list[Citation]
    retrieval_strategy: str
    confidence: float
    intent: str | None = None
    entities: list[str] = Field(default_factory=list)
    understood_as: str | None = Field(default=None, description="The question in English and complete in itself, as it was "
                                                                "searched for")
    rewritten_query: str | None = None
    retry_count: int = 0
    graph_evidence: list[dict[str, Any]] = Field(default_factory=list)
    retrieved_chunks: list[dict[str, Any]] = Field(default_factory=list)
    trace: list[TraceStep] = Field(default_factory=list)
    verification: dict[str, Any] = Field(default_factory=dict)
    latency_ms: int
    token_usage: dict[str, int] = Field(default_factory=dict)
    cached: bool = False
    language: str = "en"
    documents: list[ChatDocument] = Field(default_factory=list, description="The documents the question was limited to")


class SuggestionsOut(BaseModel):
    questions: list[str] = Field(description="Empty while there is nothing in the knowledge base to ask about")


class ConversationOut(ORMModel):
    id: uuid.UUID
    title: str
    created_at: datetime
    updated_at: datetime


class MessageOut(ORMModel):
    id: uuid.UUID
    role: str
    content: str
    retrieval_strategy: str | None
    confidence: float | None
    latency_ms: int | None = None
    sources: list[Any]
    trace: dict[str, Any]
    created_at: datetime
    feedback: int | None = None


class FeedbackRequest(BaseModel):
    rating: Literal[1, -1] = Field(description="1 = helpful (👍), -1 = not helpful (👎)")
    comment: str | None = Field(default=None, max_length=1000)
