"""Hybrid RAG retriever fusing Qdrant dense similarity and BM25 lexical search via RRF."""

from __future__ import annotations

from config import Settings, get_settings
from embeddings.bge_m3 import Embedder, get_embedder
from ingestion.ingestor import IngestionInventory
from project_intelligence.models import ProjectModel
from retrieval.bm25_index import BM25Index
from retrieval.chunker import chunk_inventory
from retrieval.models import DocumentChunk, RetrievalFilters, RetrievedChunk
from retrieval.vector_store import QdrantVectorStore


class HybridRetriever:
    """Combines dense Qdrant vector retrieval and sparse BM25 with Reciprocal Rank Fusion."""

    def __init__(
        self,
        *,
        embedder: Embedder | None = None,
        vector_store: QdrantVectorStore | None = None,
        bm25_index: BM25Index | None = None,
        settings: Settings | None = None,
    ) -> None:
        cfg = settings or get_settings()
        self.embedder = embedder or get_embedder(cfg)
        self.vector_store = vector_store or QdrantVectorStore(
            settings=cfg, vector_size=self.embedder.dimension
        )
        self.bm25_index = bm25_index or BM25Index()

    def index_project(
        self,
        project_id: str,
        inventory: IngestionInventory,
        project_model: ProjectModel | None = None,
    ) -> list[DocumentChunk]:
        """Chunk, embed, and index a project cleanly into Qdrant and BM25."""
        chunks = chunk_inventory(
            inventory,
            project_id=project_id,
            project_model=project_model,
        )
        if not chunks:
            self.vector_store.delete_project(project_id)
            self.bm25_index.delete_project(project_id)
            return []

        vectors = self.embedder.embed_documents([c.text for c in chunks])
        self.vector_store.upsert_chunks(project_id, chunks, vectors)
        self.bm25_index.index_chunks(project_id, chunks)
        return chunks

    def search(
        self,
        project_id: str,
        query: str,
        *,
        top_k: int = 5,
        filters: RetrievalFilters | None = None,
        rrf_k: int = 60,
    ) -> list[RetrievedChunk]:
        """Run hybrid dense + BM25 search with metadata filters and RRF fusion."""
        candidate_k = max(top_k * 4, 20)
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

        fused: dict[str, dict] = {}

        for rank, (chunk, score) in enumerate(dense_hits, start=1):
            rec = fused.setdefault(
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
            rec["rrf"] += 1.0 / (rrf_k + rank)
            rec["dense_rank"] = rank
            rec["dense_score"] = score

        for rank, (chunk, score) in enumerate(bm25_hits, start=1):
            rec = fused.setdefault(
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
            rec["rrf"] += 1.0 / (rrf_k + rank)
            rec["bm25_rank"] = rank
            rec["bm25_score"] = score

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
