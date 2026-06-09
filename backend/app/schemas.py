"""Pydantic schemas for Paperstack request/response and internal payloads."""

from __future__ import annotations

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field


class QueryRequest(BaseModel):
    query: str = Field(..., min_length=1)
    search_mode: Literal["all", "title", "author"] = "all"


class PaperResult(BaseModel):
    arxiv_id: str
    title: str
    authors: list[str]
    pdf_url: str
    published_date: str
    similarity_score: float = Field(..., ge=0.0, le=1.0)
    refined_query_used: str


class RagConfig(BaseModel):
    chunk_size: int = Field(default=256, ge=1)
    chunk_overlap: int = Field(default=50, ge=0)
    top_k: int = Field(default=5, ge=1)
    bm25_weight: float = Field(default=0.4, ge=0.0, le=1.0)
    semantic_weight: float = Field(default=0.6, ge=0.0, le=1.0)
    reranker_enabled: bool = False


class SessionCreate(BaseModel):
    pdf_urls: list[str] = Field(default_factory=list)
    rag_config: RagConfig


class ChatRequest(BaseModel):
    session_id: str
    query: str = Field(..., min_length=1)
    message_history: list[dict[str, Any]] = Field(default_factory=list)


class Citation(BaseModel):
    title: str
    page: int | None = None


class ChatResponse(BaseModel):
    answer: str
    citations: list[Citation] = Field(default_factory=list)
    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
    rag_latency_ms: float = Field(default=0.0, ge=0.0)
    llm_latency_ms: float = Field(default=0.0, ge=0.0)
    intent: str | None = None
    retrieval_strategy: dict[str, Any] | None = None


class JobStatus(BaseModel):
    job_id: str
    status: Literal["processing", "ready", "failed", "expired"]
    result: dict[str, Any] | None = None


class LLMLog(BaseModel):
    session_id: str
    user_id: str
    model: str
    message_index: int | None = None
    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
    rag_latency_ms: float = Field(default=0.0, ge=0.0)
    llm_latency_ms: float = Field(default=0.0, ge=0.0)
    rag_config_id: str | None = None
    intent: str | None = None
    router_model: str | None = None
    router_latency_ms: float | None = None


class IntentType(str, Enum):
    summary = "summary"
    compare = "compare"
    explain = "explain"


class RetrievalStrategy(BaseModel):
    intent: IntentType
    top_k: int = Field(..., ge=1)
    per_paper_k: int | None = Field(default=None, ge=0)
    target_paper_ids: list[str] = Field(default_factory=list)
    prefer_contiguous: bool = False


class EvalResult(BaseModel):
    session_id: str
    message_index: int = Field(..., ge=0)
    query: str
    response: str
    intent: IntentType
    rag_config_id: str | None = None
    groundedness: float | None = Field(default=None, ge=0.0, le=1.0)
    citation_accuracy: float | None = Field(default=None, ge=0.0, le=1.0)
    intent_fulfillment: float | None = Field(default=None, ge=0.0, le=1.0)
    retrieval_answer_overlap: float = Field(..., ge=0.0, le=1.0)
    context_utilisation: float = Field(..., ge=0.0, le=1.0)


__all__ = [
    "QueryRequest",
    "PaperResult",
    "SessionCreate",
    "ChatRequest",
    "ChatResponse",
    "JobStatus",
    "RagConfig",
    "EvalResult",
    "LLMLog",
    "Citation",
    "IntentType",
    "RetrievalStrategy",
]
