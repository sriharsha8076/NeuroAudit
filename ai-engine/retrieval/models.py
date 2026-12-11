"""Pydantic models for RAG chunks, metadata filters, 5-pipeline routing, and hybrid hits."""

from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field

from graph.models import GraphExpansionResult

ChunkKind = Literal[
    "method",
    "class",
    "config_block",
    "schema",
    "openapi",
    "sql_table",
    "markdown_section",
    "pom",
    "incident",
    "lineage",
    "text",
]

PipelineKind = Literal["code", "contract", "business", "historical", "lineage"]


class DocumentChunk(BaseModel):
    """Indexable chunk of code, config, contract, documentation, history, or lineage."""

    chunk_id: str
    project_id: str
    pipeline: PipelineKind = "code"
    service: str
    file_path: str
    file_name: str
    line_start: int
    line_end: int
    chunk_kind: ChunkKind
    symbol_name: str | None = None
    events: list[str] = Field(default_factory=list)
    fields: list[str] = Field(default_factory=list)
    text: str


class HistoricalIncident(BaseModel):
    """Past verified bug/incident or fix record indexed into the `historical` pipeline."""

    incident_id: str
    project_id: str
    category: str
    service: str
    event: str = ""
    field: str = ""
    title: str
    summary: str
    root_cause: str
    fix_recommendation: str
    file_path: str
    line_start: int = 1
    line_end: int = 1
    severity: str = "HIGH"


class RetrievalFilters(BaseModel):
    """Optional metadata filters enforced across Qdrant, BM25, and pipelines."""

    service: str | None = None
    file: str | None = None
    event: str | None = None
    field: str | None = None
    pipeline: PipelineKind | None = None


class RetrievedChunk(BaseModel):
    """Hybrid search result combining Qdrant dense, BM25 sparse, and optional cross-encoder reranking."""

    chunk: DocumentChunk
    score: float
    dense_rank: int | None = None
    bm25_rank: int | None = None
    dense_score: float | None = None
    bm25_score: float | None = None
    rerank_score: float | None = None


class RouteDecision(BaseModel):
    """Query routing decision across NeuroAudit's five specialized RAG pipelines."""

    query: str
    selected_pipelines: list[PipelineKind]
    pipeline_weights: dict[PipelineKind, float]
    intent: str
    reasons: dict[PipelineKind, str] = Field(default_factory=dict)


class QueryRewriteResult(BaseModel):
    """Result of rewriting an analytical query or finding into focused search queries."""

    original_query: str
    rewritten_queries: list[str]
    applied_expansions: list[str] = Field(default_factory=list)


class CompressedContextItem(BaseModel):
    """Line-preserving compressed excerpt extracted from a retrieved chunk."""

    chunk_id: str
    pipeline: PipelineKind
    service: str
    file_path: str
    symbol_name: str | None = None
    score: float
    original_line_start: int
    original_line_end: int
    compressed_line_start: int
    compressed_line_end: int
    compressed_text: str
    original_chars: int
    compressed_chars: int


class RagQueryResponse(BaseModel):
    """API response wrapper for hybrid RRF, 5-pipeline routed, reranked, and compressed RAG search."""

    project_id: str
    query: str
    filters: RetrievalFilters = Field(default_factory=RetrievalFilters)
    results: list[RetrievedChunk] = Field(default_factory=list)
    route: RouteDecision | None = None
    pipeline_hits: dict[str, int] = Field(default_factory=dict)
    graph_expansion: GraphExpansionResult | None = None
    rewrite: QueryRewriteResult | None = None
    compressed_context: list[CompressedContextItem] = Field(default_factory=list)
    compression_ratio: float | None = None
