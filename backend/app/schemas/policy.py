"""Pydantic request and response schemas for Phase 5 Policy Assistant RAG endpoints."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class PolicyCitation(BaseModel):
    chunk_id: str = ""
    document_name: str
    page_number: int | None = None
    section_heading: str | None = None
    similarity: float
    excerpt: str


SupportedPolicyLanguage = Literal["en", "hi", "mr", "kn"]


class PolicyChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(..., min_length=2, max_length=2000)
    conversation_id: str | None = Field(default=None, min_length=8)
    top_k: int | None = Field(default=None, ge=1, le=20)
    document_name: str | None = Field(default=None, max_length=255)
    language: SupportedPolicyLanguage = Field(default="en")


class PolicyChatResponse(BaseModel):
    conversation_id: str
    conversation_title: str
    user_message_id: str | None = None
    message_id: str
    answer: str
    citations: list[PolicyCitation] = Field(default_factory=list)
    grounded: bool
    retrieved_count: int
    documents_indexed: int
    model_used: str
    disclaimer: str
    language: str = "en"
    created_at: str | None = None


class PolicyFeedbackRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message_id: str = Field(..., min_length=8)
    rating: Literal["helpful", "not_helpful"]
    comment: str | None = Field(default=None, max_length=1000)


class PolicyFeedbackResponse(BaseModel):
    id: str | None = None
    message_id: str
    conversation_id: str
    rating: Literal["helpful", "not_helpful"]
    comment: str | None = None
    created_at: str | None = None


class PolicyConversationItem(BaseModel):
    id: str
    farmer_id: str
    title: str
    created_at: str
    updated_at: str


class PolicyMessageItem(BaseModel):
    id: str
    conversation_id: str
    farmer_id: str
    role: Literal["user", "assistant"]
    content: str
    citations: list[PolicyCitation] = Field(default_factory=list)
    grounded: bool = False
    retrieved_count: int = 0
    model_name: str | None = None
    created_at: str
    feedback: dict[str, Any] | None = None


class PolicyDocumentMeta(BaseModel):
    id: str
    document_name: str
    source_type: str
    total_pages: int
    chunk_count: int
    updated_at: str | None = None


class PolicyHistoryResponse(BaseModel):
    conversations: list[PolicyConversationItem] = Field(default_factory=list)
    active_conversation_id: str | None = None
    messages: list[PolicyMessageItem] = Field(default_factory=list)
    documents_indexed: int = 0
    documents: list[PolicyDocumentMeta] = Field(default_factory=list)
    suggested_questions: list[str] = Field(default_factory=list)
    disclaimer: str
