"""Five specialized RAG pipelines (Code, Contract, Business, Historical, Lineage) and routed engine."""

from __future__ import annotations

from typing import TYPE_CHECKING

from graph.models import GraphExpansionResult
from retrieval.models import (
    PipelineKind,
    RetrievalFilters,
    RetrievedChunk,
    RouteDecision,
)
from retrieval.router import RagPipelineRouter

if TYPE_CHECKING:
    from retrieval.hybrid import HybridRetriever


class ScopedRagPipeline:
    """Base pipeline executing hybrid search strictly scoped to one PipelineKind."""

    pipeline: PipelineKind

    def __init__(self, retriever: HybridRetriever, pipeline: PipelineKind | None = None) -> None:
        self.retriever = retriever
        if pipeline is not None:
            self.pipeline = pipeline

    def retrieve(
        self,
        project_id: str,
        query: str,
        *,
        top_k: int = 5,
        filters: RetrievalFilters | None = None,
    ) -> list[RetrievedChunk]:
        """Run hybrid retrieval filtered to this pipeline."""
        scoped_filters = (
            filters.model_copy(update={"pipeline": self.pipeline})
            if filters is not None
            else RetrievalFilters(pipeline=self.pipeline)
        )
        return self.retriever.search(
            project_id,
            query,
            top_k=top_k,
            filters=scoped_filters,
            use_graph=False,
        )


class CodeRagPipeline(ScopedRagPipeline):
    """Pipeline 1: Java microservice classes, methods, listeners, producers, and POM builds."""

    pipeline: PipelineKind = "code"


class ContractRagPipeline(ScopedRagPipeline):
    """Pipeline 2: YAML configs, JSON schemas, OpenAPI specs, and SQL DDL table contracts."""

    pipeline: PipelineKind = "contract"


class BusinessRagPipeline(ScopedRagPipeline):
    """Pipeline 3: Markdown architecture docs, domain invariants, unit & currency rules."""

    pipeline: PipelineKind = "business"


class HistoricalRagPipeline(ScopedRagPipeline):
    """Pipeline 4: Historical incidents, past bugs, root causes, and verified fix records."""

    pipeline: PipelineKind = "historical"


class LineageRagPipeline(ScopedRagPipeline):
    """Pipeline 5: Cross-service event, field, table, and rule lineage enhanced with Neo4j expansion."""

    pipeline: PipelineKind = "lineage"

    def retrieve(
        self,
        project_id: str,
        query: str,
        *,
        top_k: int = 5,
        filters: RetrievalFilters | None = None,
    ) -> list[RetrievedChunk]:
        scoped_filters = (
            filters.model_copy(update={"pipeline": self.pipeline})
            if filters is not None
            else RetrievalFilters(pipeline=self.pipeline)
        )
        results, _exp = self.retriever.search_with_graph(
            project_id,
            query,
            top_k=top_k,
            filters=scoped_filters,
        )
        return results


class FivePipelineRagEngine:
    """Orchestrates RagPipelineRouter and merges results across the five RAG pipelines."""

    def __init__(
        self,
        retriever: HybridRetriever,
        *,
        router: RagPipelineRouter | None = None,
    ) -> None:
        self.retriever = retriever
        self.router = router or RagPipelineRouter()
        self.pipelines: dict[PipelineKind, ScopedRagPipeline] = {
            "code": CodeRagPipeline(retriever),
            "contract": ContractRagPipeline(retriever),
            "business": BusinessRagPipeline(retriever),
            "historical": HistoricalRagPipeline(retriever),
            "lineage": LineageRagPipeline(retriever),
        }

    def query(
        self,
        project_id: str,
        query: str,
        *,
        top_k: int = 5,
        filters: RetrievalFilters | None = None,
        finding_category: str | None = None,
        expand_graph: bool = False,
        rrf_k: int = 60,
    ) -> tuple[list[RetrievedChunk], RouteDecision, dict[str, int], GraphExpansionResult | None]:
        """Route a query across the five pipelines and merge results by weighted RRF."""
        decision = self.router.route(
            query,
            explicit_pipeline=filters.pipeline if filters else None,
            finding_category=finding_category,
        )
        per_pipe_k = max(top_k * 2, 10)
        fused: dict[str, dict] = {}
        pipeline_hits: dict[str, int] = {}

        for pipe in decision.selected_pipelines:
            weight = decision.pipeline_weights.get(pipe, 1.0)
            hits = self.pipelines[pipe].retrieve(
                project_id,
                query,
                top_k=per_pipe_k,
                filters=filters,
            )
            pipeline_hits[pipe] = len(hits)
            for rank, hit in enumerate(hits, start=1):
                cid = hit.chunk.chunk_id
                rec = fused.setdefault(
                    cid,
                    {
                        "chunk": hit.chunk,
                        "score": 0.0,
                        "dense_rank": hit.dense_rank,
                        "bm25_rank": hit.bm25_rank,
                        "dense_score": hit.dense_score,
                        "bm25_score": hit.bm25_score,
                    },
                )
                # Blend router affinity weight with pipeline RRF rank.
                rec["score"] += weight * (1.0 / (rrf_k + rank) + 0.5 * hit.score)

        # Fallback if strictly routed pipeline(s) had zero indexed chunks for this project.
        if not fused and (filters is None or filters.pipeline is None):
            unscoped = self.retriever.search(
                project_id,
                query,
                top_k=per_pipe_k,
                filters=filters,
                use_graph=expand_graph,
            )
            for rank, hit in enumerate(unscoped, start=1):
                cid = hit.chunk.chunk_id
                fused[cid] = {
                    "chunk": hit.chunk,
                    "score": 0.5 / (rrf_k + rank) + hit.score,
                    "dense_rank": hit.dense_rank,
                    "bm25_rank": hit.bm25_rank,
                    "dense_score": hit.dense_score,
                    "bm25_score": hit.bm25_score,
                }

        graph_expansion: GraphExpansionResult | None = None
        if expand_graph or "lineage" in decision.selected_pipelines:
            graph_expansion = self.retriever.graph_store.expand_for_query(
                project_id,
                query,
                seed_service=filters.service if filters else None,
                seed_event=filters.event if filters else None,
                seed_field=filters.field if filters else None,
            )
            if expand_graph and graph_expansion.expansion_terms:
                extra_hits, _ = self.retriever.search_with_graph(
                    project_id,
                    query,
                    top_k=per_pipe_k,
                    filters=filters,
                )
                for rank, hit in enumerate(extra_hits, start=1):
                    cid = hit.chunk.chunk_id
                    rec = fused.setdefault(
                        cid,
                        {
                            "chunk": hit.chunk,
                            "score": 0.0,
                            "dense_rank": hit.dense_rank,
                            "bm25_rank": hit.bm25_rank,
                            "dense_score": hit.dense_score,
                            "bm25_score": hit.bm25_score,
                        },
                    )
                    rec["score"] += 0.4 / (rrf_k + rank)

        ranked = sorted(
            fused.values(),
            key=lambda item: (-item["score"], item["chunk"].chunk_id),
        )
        results = [
            RetrievedChunk(
                chunk=item["chunk"],
                score=item["score"],
                dense_rank=item["dense_rank"],
                bm25_rank=item["bm25_rank"],
                dense_score=item["dense_score"],
                bm25_score=item["bm25_score"],
            )
            for item in ranked[:top_k]
        ]
        return results, decision, pipeline_hits, graph_expansion
