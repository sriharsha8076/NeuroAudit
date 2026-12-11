"""Pydantic models for RAG chunks, metadata filters, and hybrid search hits."""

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
    "text",
]

PipelineKind = Literal["code", "contract", "business", "historical", "lineage"]


class DocumentChunk(BaseModel):
    """Indexable chunk of code, config, contract, or documentation with line evidence."""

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


class RetrievalFilters(BaseModel):
    """Optional metadata filters enforced across both Qdrant and BM25."""

    service: str | None = None
    file: str | None = None
    event: str | None = None
    field: str | None = None
    pipeline: PipelineKind | None = None


class RetrievedChunk(BaseModel):
    """Hybrid search result combining Qdrant dense and BM25 sparse rankings via RRF."""

    chunk: DocumentChunk
    score: float
    dense_rank: int | None = None
    bm25_rank: int | None = None
    dense_score: float | None = None
    bm25_score: float | None = None


class RagQueryResponse(BaseModel):
    """API response wrapper for hybrid RRF and graph-assisted RAG search."""

    project_id: str
    query: str
    filters: RetrievalFilters = Field(default_factory=RetrievalFilters)
    results: list[RetrievedChunk] = Field(default_factory=list)
    graph_expansion: GraphExpansionResult | None = None
