"""Pydantic models for NeuroAudit's Neo4j property graph and impact analysis."""

from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field

NodeLabel = Literal[
    "Service",
    "Event",
    "Field",
    "Unit",
    "DatabaseTable",
    "API",
    "Rule",
]

EdgeType = Literal[
    "PRODUCES",
    "CONSUMES",
    "CONTAINS",
    "HAS_UNIT",
    "USES",
    "CALLS",
    "CONSTRAINS",
]


class GraphNode(BaseModel):
    """Node in the multi-tenant NeuroAudit knowledge graph."""

    node_id: str
    project_id: str
    label: NodeLabel
    name: str
    properties: dict[str, Any] = Field(default_factory=dict)


class GraphEdge(BaseModel):
    """Directed relationship in the NeuroAudit knowledge graph."""

    project_id: str
    source_id: str
    target_id: str
    rel_type: EdgeType
    properties: dict[str, Any] = Field(default_factory=dict)


class ProjectKnowledgeGraph(BaseModel):
    """Complete serialized property graph for a single project."""

    project_id: str
    nodes: list[GraphNode] = Field(default_factory=list)
    edges: list[GraphEdge] = Field(default_factory=list)
    node_counts_by_label: dict[str, int] = Field(default_factory=dict)
    edge_counts_by_type: dict[str, int] = Field(default_factory=dict)


class GraphBuildResponse(BaseModel):
    """Summary returned after building/upserting a project graph in Neo4j."""

    project_id: str
    backend: str
    nodes_count: int
    edges_count: int
    node_counts_by_label: dict[str, int] = Field(default_factory=dict)
    edge_counts_by_type: dict[str, int] = Field(default_factory=dict)


class GraphImpactRequest(BaseModel):
    """Query payload for cross-service graph impact analysis."""

    project_id: str = Field(..., min_length=1)
    target: str = Field(..., min_length=1)


class ImpactAnalysisResponse(BaseModel):
    """Impact analysis report answering which services, APIs, events, fields, and tables are affected."""

    project_id: str
    target: str
    target_kind: str
    affected_services: list[str] = Field(default_factory=list)
    affected_apis: list[str] = Field(default_factory=list)
    affected_events: list[str] = Field(default_factory=list)
    affected_fields: list[str] = Field(default_factory=list)
    affected_tables: list[str] = Field(default_factory=list)
    constraining_rules: list[str] = Field(default_factory=list)
    propagation_paths: list[str] = Field(default_factory=list)
    evidence_refs: list[dict[str, Any]] = Field(default_factory=list)


class GraphExpansionResult(BaseModel):
    """Graph-assisted retrieval context expanded from entities matched in query/filters."""

    project_id: str
    seed_entities: list[str] = Field(default_factory=list)
    matched_services: list[str] = Field(default_factory=list)
    matched_events: list[str] = Field(default_factory=list)
    matched_fields: list[str] = Field(default_factory=list)
    matched_tables: list[str] = Field(default_factory=list)
    matched_apis: list[str] = Field(default_factory=list)
    matched_rules: list[str] = Field(default_factory=list)
    expansion_terms: list[str] = Field(default_factory=list)
    lineage_paths: list[str] = Field(default_factory=list)
