"""Hybrid RAG retriever fusing Qdrant dense similarity and BM25 lexical search via RRF."""

from __future__ import annotations

from collections.abc import Sequence

from config import Settings, get_settings
from embeddings.bge_m3 import Embedder, get_embedder
from graph.builder import build_knowledge_graph
from graph.models import GraphExpansionResult
from graph.neo4j_store import KnowledgeGraphStore
from ingestion.ingestor import IngestionInventory
from project_intelligence.models import ProjectModel
from retrieval.advanced import AdvancedRagPipeline
from retrieval.bm25_index import BM25Index
from retrieval.chunker import chunk_inventory, incident_to_chunk
from retrieval.compressor import ContextualCompressor
from retrieval.models import (
    DocumentChunk,
    HistoricalIncident,
    RagQueryResponse,
    RetrievalFilters,
    RetrievedChunk,
    RouteDecision,
)
from retrieval.pipelines import FivePipelineRagEngine
from retrieval.reranker import Reranker, get_reranker
from retrieval.rewriter import RagQueryRewriter
from retrieval.router import RagPipelineRouter
from retrieval.vector_store import QdrantVectorStore


class HybridRetriever:
    """Combines dense Qdrant vector retrieval, sparse BM25, and optional Neo4j graph expansion."""

    def __init__(
        self,
        *,
        embedder: Embedder | None = None,
        vector_store: QdrantVectorStore | None = None,
        bm25_index: BM25Index | None = None,
        graph_store: KnowledgeGraphStore | None = None,
        reranker: Reranker | None = None,
        query_rewriter: RagQueryRewriter | None = None,
        compressor: ContextualCompressor | None = None,
        settings: Settings | None = None,
    ) -> None:
        cfg = settings or get_settings()
        self.embedder = embedder or get_embedder(cfg)
        self.vector_store = vector_store or QdrantVectorStore(
            settings=cfg, vector_size=self.embedder.dimension
        )
        self.bm25_index = bm25_index or BM25Index()
        self.graph_store = graph_store or KnowledgeGraphStore(settings=cfg)
        self.router = RagPipelineRouter()
        self.reranker = reranker or get_reranker(cfg)
        self.query_rewriter = query_rewriter or RagQueryRewriter()
        self.compressor = compressor or ContextualCompressor()

    def index_project(
        self,
        project_id: str,
        inventory: IngestionInventory,
        project_model: ProjectModel | None = None,
        historical_incidents: Sequence[HistoricalIncident] | None = None,
    ) -> list[DocumentChunk]:
        """Chunk, embed, and index a project cleanly into Qdrant, BM25, and knowledge graph."""
        chunks = chunk_inventory(
            inventory,
            project_id=project_id,
            project_model=project_model,
            historical_incidents=historical_incidents,
        )
        if not chunks:
            self.vector_store.delete_project(project_id)
            self.bm25_index.delete_project(project_id)
            self.graph_store.delete_project(project_id)
            return []

        vectors = self.embedder.embed_documents([c.text for c in chunks])
        self.vector_store.upsert_chunks(project_id, chunks, vectors)
        self.bm25_index.index_chunks(project_id, chunks)
        if project_model is not None:
            graph = build_knowledge_graph(project_model, project_id=project_id)
            self.graph_store.upsert_graph(graph)
        return chunks

    def index_incidents(
        self,
        project_id: str,
        incidents: Sequence[HistoricalIncident],
    ) -> list[DocumentChunk]:
        """Index historical incidents/fixes into the project's `historical` RAG pipeline."""
        chunks = [
            incident_to_chunk(inc.model_copy(update={"project_id": project_id}))
            for inc in incidents
        ]
        if not chunks:
            return []
        vectors = self.embedder.embed_documents([c.text for c in chunks])
        self.vector_store.upsert_chunks(project_id, chunks, vectors, replace=False)
        self.bm25_index.add_chunks(project_id, chunks)
        return chunks

    def _fuse_dense_bm25(
        self,
        project_id: str,
        query: str,
        *,
        candidate_k: int,
        filters: RetrievalFilters | None,
        rrf_k: int,
        weight: float = 1.0,
        fused: dict[str, dict] | None = None,
    ) -> dict[str, dict]:
        table = fused if fused is not None else {}
        q_vec = self.embedder.embed_query(query)
        dense_hits = self.vector_store.search(
            project_id,
            q_vec,
            top_k=candidate_k,
            filters=filters,
        )
        bm25_hits = self.bm25_index.search(
            project_id,
            query,
            top_k=candidate_k,
            filters=filters,
        )

        for rank, (chunk, score) in enumerate(dense_hits, start=1):
            rec = table.setdefault(
                chunk.chunk_id,
                {
                    "chunk": chunk,
                    "rrf": 0.0,
                    "dense_rank": None,
                    "bm25_rank": None,
                    "dense_score": None,
                    "bm25_score": None,
                },
            )
            rec["rrf"] += weight / (rrf_k + rank)
            if rec["dense_rank"] is None or rank < rec["dense_rank"]:
                rec["dense_rank"] = rank
                rec["dense_score"] = score

        for rank, (chunk, score) in enumerate(bm25_hits, start=1):
            rec = table.setdefault(
                chunk.chunk_id,
                {
                    "chunk": chunk,
                    "rrf": 0.0,
                    "dense_rank": None,
                    "bm25_rank": None,
                    "dense_score": None,
                    "bm25_score": None,
                },
            )
            rec["rrf"] += weight / (rrf_k + rank)
            if rec["bm25_rank"] is None or rank < rec["bm25_rank"]:
                rec["bm25_rank"] = rank
                rec["bm25_score"] = score

        return table

    def search_with_graph(
        self,
        project_id: str,
        query: str,
        *,
        top_k: int = 5,
        filters: RetrievalFilters | None = None,
        rrf_k: int = 60,
    ) -> tuple[list[RetrievedChunk], GraphExpansionResult]:
        """Run hybrid search augmented by Neo4j knowledge graph entity expansion."""
        candidate_k = max(top_k * 4, 20)
        fused = self._fuse_dense_bm25(
            project_id,
            query,
            candidate_k=candidate_k,
            filters=filters,
            rrf_k=rrf_k,
            weight=1.0,
        )

        expansion = self.graph_store.expand_for_query(
            project_id,
            query,
            seed_service=filters.service if filters else None,
            seed_event=filters.event if filters else None,
            seed_field=filters.field if filters else None,
        )
        if expansion.expansion_terms:
            expanded_query = f"{query} {' '.join(expansion.expansion_terms[:8])}"
            self._fuse_dense_bm25(
                project_id,
                expanded_query,
                candidate_k=candidate_k,
                filters=filters,
                rrf_k=rrf_k,
                weight=0.65,
                fused=fused,
            )

        ranked = sorted(
            fused.values(),
            key=lambda r: (
                -r["rrf"],
                -(r["bm25_score"] or 0.0),
                -(r["dense_score"] or 0.0),
                r["chunk"].chunk_id,
            ),
        )
        results = [
            RetrievedChunk(
                chunk=item["chunk"],
                score=item["rrf"],
                dense_rank=item["dense_rank"],
                bm25_rank=item["bm25_rank"],
                dense_score=item["dense_score"],
                bm25_score=item["bm25_score"],
            )
            for item in ranked[:top_k]
        ]
        return results, expansion

    def search(
        self,
        project_id: str,
        query: str,
        *,
        top_k: int = 5,
        filters: RetrievalFilters | None = None,
        rrf_k: int = 60,
        use_graph: bool = False,
    ) -> list[RetrievedChunk]:
        """Run hybrid dense + BM25 search with metadata filters, RRF, and optional graph expansion."""
        if use_graph:
            results, _expansion = self.search_with_graph(
                project_id,
                query,
                top_k=top_k,
                filters=filters,
                rrf_k=rrf_k,
            )
            return results

        candidate_k = max(top_k * 4, 20)
        fused = self._fuse_dense_bm25(
            project_id,
            query,
            candidate_k=candidate_k,
            filters=filters,
            rrf_k=rrf_k,
            weight=1.0,
        )
        ranked = sorted(
            fused.values(),
            key=lambda r: (
                -r["rrf"],
                -(r["bm25_score"] or 0.0),
                -(r["dense_score"] or 0.0),
                r["chunk"].chunk_id,
            ),
        )
        return [
            RetrievedChunk(
                chunk=item["chunk"],
                score=item["rrf"],
                dense_rank=item["dense_rank"],
                bm25_rank=item["bm25_rank"],
                dense_score=item["dense_score"],
                bm25_score=item["bm25_score"],
            )
            for item in ranked[:top_k]
        ]

    def search_routed(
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
        """Route a query across the five RAG pipelines and fuse ranked hits."""
        engine = FivePipelineRagEngine(self, router=self.router)
        return engine.query(
            project_id,
            query,
            top_k=top_k,
            filters=filters,
            finding_category=finding_category,
            expand_graph=expand_graph,
            rrf_k=rrf_k,
        )

    def search_advanced(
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
        """Run S16 pipeline: query rewriting -> routed retrieval -> cross-encoder rerank -> compression."""
        return AdvancedRagPipeline(self).run(
            project_id,
            query,
            top_k=top_k,
            candidate_k=candidate_k,
            filters=filters,
            finding_category=finding_category,
            use_router=use_router,
            expand_graph=expand_graph,
            rewrite=rewrite,
            rerank=rerank,
            compress=compress,
        )
