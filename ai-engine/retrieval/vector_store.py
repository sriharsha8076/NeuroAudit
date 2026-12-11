"""Qdrant vector store with per-project collections and mandatory project_id filtering."""

from __future__ import annotations

import hashlib
import re
from typing import Sequence

from qdrant_client import QdrantClient, models

from config import Settings
from retrieval.models import DocumentChunk, RetrievalFilters


def project_collection_name(project_id: str) -> str:
    """Return a deterministic Qdrant collection name scoped to a single project."""
    safe = re.sub(r"[^a-zA-Z0-9_-]", "_", project_id)[:32] or "proj"
    digest = hashlib.sha256(project_id.encode("utf-8")).hexdigest()[:8]
    return f"neuroaudit_{safe}_{digest}"


class QdrantVectorStore:
    """Qdrant-backed dense vector store enforcing strict per-project isolation."""

    def __init__(
        self,
        *,
        client: QdrantClient | None = None,
        settings: Settings | None = None,
        vector_size: int = 1024,
    ) -> None:
        if client is not None:
            self.client = client
        elif settings is not None and settings.qdrant_location == ":memory:":
            self.client = QdrantClient(":memory:")
        elif settings is not None and settings.qdrant_location not in {"", ":memory:"}:
            self.client = QdrantClient(path=settings.qdrant_location)
        elif settings is not None:
            self.client = QdrantClient(host=settings.qdrant_host, port=settings.qdrant_port)
        else:
            self.client = QdrantClient(":memory:")
        self.vector_size = vector_size

    def _ensure_collection(self, collection_name: str) -> None:
        if not self.client.collection_exists(collection_name):
            self.client.create_collection(
                collection_name=collection_name,
                vectors_config=models.VectorParams(
                    size=self.vector_size,
                    distance=models.Distance.COSINE,
                ),
            )

    def upsert_chunks(
        self,
        project_id: str,
        chunks: Sequence[DocumentChunk],
        vectors: Sequence[Sequence[float]],
        *,
        replace: bool = True,
    ) -> int:
        """Store embedded chunks inside the project's isolated Qdrant collection."""
        if len(chunks) != len(vectors):
            raise ValueError("chunks and vectors must have identical length")

        collection = project_collection_name(project_id)
        if replace and self.client.collection_exists(collection):
            self.client.delete_collection(collection)
        self._ensure_collection(collection)

        points: list[models.PointStruct] = []
        for chunk, vec in zip(chunks, vectors):
            if chunk.project_id != project_id:
                raise ValueError(
                    f"Cross-project write rejected: chunk.project_id={chunk.project_id!r} != {project_id!r}"
                )
            payload = chunk.model_dump()
            points.append(
                models.PointStruct(
                    id=chunk.chunk_id,
                    vector=list(vec),
                    payload=payload,
                )
            )

        if points:
            self.client.upsert(collection_name=collection, points=points)
        return len(points)

    def delete_project(self, project_id: str) -> None:
        collection = project_collection_name(project_id)
        if self.client.collection_exists(collection):
            self.client.delete_collection(collection)

    @staticmethod
    def _build_filter(
        project_id: str,
        filters: RetrievalFilters | None,
    ) -> models.Filter:
        must: list[models.Condition] = [
            models.FieldCondition(
                key="project_id",
                match=models.MatchValue(value=project_id),
            )
        ]
        if filters is not None:
            if filters.service:
                must.append(
                    models.FieldCondition(
                        key="service",
                        match=models.MatchValue(value=filters.service),
                    )
                )
            if filters.pipeline:
                must.append(
                    models.FieldCondition(
                        key="pipeline",
                        match=models.MatchValue(value=filters.pipeline),
                    )
                )
            if filters.file:
                key = "file_path" if "/" in filters.file else "file_name"
                must.append(
                    models.FieldCondition(
                        key=key,
                        match=models.MatchValue(value=filters.file),
                    )
                )
            if filters.event:
                must.append(
                    models.FieldCondition(
                        key="events",
                        match=models.MatchValue(value=filters.event),
                    )
                )
            if filters.field:
                must.append(
                    models.FieldCondition(
                        key="fields",
                        match=models.MatchValue(value=filters.field),
                    )
                )
        return models.Filter(must=must)

    def search(
        self,
        project_id: str,
        query_vector: Sequence[float],
        *,
        top_k: int = 20,
        filters: RetrievalFilters | None = None,
    ) -> list[tuple[DocumentChunk, float]]:
        """Query the project's collection with mandatory project_id and metadata filters."""
        collection = project_collection_name(project_id)
        if not self.client.collection_exists(collection):
            return []

        q_filter = self._build_filter(project_id, filters)
        res = self.client.query_points(
            collection_name=collection,
            query=list(query_vector),
            query_filter=q_filter,
            limit=top_k,
            with_payload=True,
        )
        hits: list[tuple[DocumentChunk, float]] = []
        for pt in res.points:
            if pt.payload is None:
                continue
            chunk = DocumentChunk.model_validate(pt.payload)
            if chunk.project_id != project_id:
                continue
            hits.append((chunk, float(pt.score)))
        return hits
