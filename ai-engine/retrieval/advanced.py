"""Advanced RAG pipeline: query rewriting -> multi-pipeline retrieval -> cross-encoder rerank -> compression."""

from __future__ import annotations

from typing import TYPE_CHECKING

from graph.models import GraphExpansionResult
from retrieval.compressor import ContextualCompressor
from retrieval.models import (
    CompressedContextItem,
    QueryRewriteResult,
    RagQueryResponse,
    RetrievalFilters,
    RetrievedChunk,
    RouteDecision,
)
from retrieval.reranker import Reranker
from retrieval.rewriter import RagQueryRewriter

if TYPE_CHECKING:
    from retrieval.hybrid import HybridRetriever


class AdvancedRagPipeline:
    """Executes query rewriting, routed/graph retrieval, cross-encoder reranking, and compression."""

    def __init__(
        self,
        retriever: HybridRetriever,
        *,
        rewriter: RagQueryRewriter | None = None,
        reranker: Reranker | None = None,
        compressor: ContextualCompressor | None = None,
    ) -> None:
        self.retriever = retriever
        self.rewriter = rewriter or retriever.query_rewriter
        self.reranker = reranker or retriever.reranker
        self.compressor = compressor or retriever.compressor

    def run(
        self,
        project_id: str,
        query: str,
        *,
        top_k: int = 5,
        candidate_k: int = 12,
        filters: RetrievalFilters | None = None,
        finding_category: str | None = None,
        use_router: bool = True,
        expand_graph: bool = False,
        rewrite: bool = True,
        rerank: bool = True,
        compress: bool = True,
    ) -> RagQueryResponse:
        """Execute full S16 retrieval pipeline strictly scoped to project_id."""
        rewrite_res: QueryRewriteResult | None = None
        queries_with_weights: list[tuple[str, float]] = [(query, 1.0)]

        if rewrite:
            rewrite_res = self.rewriter.rewrite_query(
                query,
                service=filters.service if filters else None,
                event=filters.event if filters else None,
                field=filters.field if filters else None,
            )
            for rq in rewrite_res.rewritten_queries[:2]:
                queries_with_weights.append((rq, 0.55))

        candidate_limit = max(top_k, candidate_k) if rerank else top_k
        fused: dict[str, dict] = {}
        route: RouteDecision | None = None
        pipeline_hits: dict[str, int] = {}
        graph_expansion: GraphExpansionResult | None = None

        for idx, (q_text, q_weight) in enumerate(queries_with_weights):
            if use_router:
                hits, q_route, q_pipe_hits, q_exp = self.retriever.search_routed(
                    project_id,
                    q_text,
                    top_k=candidate_limit,
                    filters=filters,
                    finding_category=finding_category,
                    expand_graph=(expand_graph and idx == 0),
                )
                if idx == 0:
                    route = q_route
                    pipeline_hits = q_pipe_hits
                    graph_expansion = q_exp
            elif expand_graph and idx == 0:
                hits, graph_expansion = self.retriever.search_with_graph(
                    project_id,
                    q_text,
                    top_k=candidate_limit,
                    filters=filters,
                )
            else:
                hits = self.retriever.search(
                    project_id,
                    q_text,
                    top_k=candidate_limit,
                    filters=filters,
                )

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
                rec["score"] += q_weight * hit.score
                if hit.dense_rank is not None and (
                    rec["dense_rank"] is None or hit.dense_rank < rec["dense_rank"]
                ):
                    rec["dense_rank"] = hit.dense_rank
                    rec["dense_score"] = hit.dense_score
                if hit.bm25_rank is not None and (
                    rec["bm25_rank"] is None or hit.bm25_rank < rec["bm25_rank"]
                ):
                    rec["bm25_rank"] = hit.bm25_rank
                    rec["bm25_score"] = hit.bm25_score

        merged = sorted(fused.values(), key=lambda r: (-r["score"], r["chunk"].chunk_id))
        candidates = [
            RetrievedChunk(
                chunk=item["chunk"],
                score=item["score"],
                dense_rank=item["dense_rank"],
                bm25_rank=item["bm25_rank"],
                dense_score=item["dense_score"],
                bm25_score=item["bm25_score"],
            )
            for item in merged[:candidate_limit]
        ]

        final_hits = (
            self.reranker.rerank(query, candidates, top_k=top_k)
            if rerank and candidates
            else candidates[:top_k]
        )

        compressed_items: list[CompressedContextItem] = []
        compression_ratio: float | None = None
        if compress and final_hits:
            extra = rewrite_res.rewritten_queries if rewrite_res else ()
            compressed_items, compression_ratio = self.compressor.compress(
                final_hits,
                query,
                extra_terms=extra,
            )

        return RagQueryResponse(
            project_id=project_id,
            query=query,
            filters=filters or RetrievalFilters(),
            results=final_hits,
            route=route,
            pipeline_hits=pipeline_hits,
            graph_expansion=graph_expansion,
            rewrite=rewrite_res,
            compressed_context=compressed_items,
            compression_ratio=compression_ratio,
        )
