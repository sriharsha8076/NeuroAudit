"""Per-project BM25 lexical index with metadata filtering."""

from __future__ import annotations

from rank_bm25 import BM25Okapi

from embeddings.bge_m3 import tokenize_for_search
from retrieval.models import DocumentChunk, RetrievalFilters


def chunk_matches_filters(
    chunk: DocumentChunk,
    project_id: str,
    filters: RetrievalFilters | None,
) -> bool:
    """Enforce project isolation and optional metadata predicates on a chunk."""
    if chunk.project_id != project_id:
        return False
    if filters is None:
        return True
    if filters.service and chunk.service != filters.service:
        return False
    if filters.pipeline and chunk.pipeline != filters.pipeline:
        return False
    if filters.file:
        if "/" in filters.file:
            if chunk.file_path != filters.file:
                return False
        elif chunk.file_name != filters.file and chunk.file_path != filters.file:
            return False
    if filters.event and filters.event not in chunk.events:
        return False
    if filters.field and filters.field not in chunk.fields:
        return False
    return True


class BM25Index:
    """In-memory per-project BM25Okapi index over DocumentChunks."""

    def __init__(self) -> None:
        self._projects: dict[str, tuple[list[DocumentChunk], BM25Okapi]] = {}

    def index_chunks(self, project_id: str, chunks: list[DocumentChunk]) -> None:
        """Index chunks strictly under project_id namespace."""
        scoped = [c for c in chunks if c.project_id == project_id]
        if not scoped:
            self._projects.pop(project_id, None)
            return
        corpus_tokens = [tokenize_for_search(c.text) for c in scoped]
        bm25 = BM25Okapi(corpus_tokens)
        self._projects[project_id] = (scoped, bm25)

    def add_chunks(self, project_id: str, chunks: list[DocumentChunk]) -> None:
        """Append/update chunks in the project's BM25 index without erasing prior chunks."""
        existing = list(self._projects[project_id][0]) if project_id in self._projects else []
        by_id = {c.chunk_id: c for c in existing if c.project_id == project_id}
        for c in chunks:
            if c.project_id == project_id:
                by_id[c.chunk_id] = c
        self.index_chunks(project_id, list(by_id.values()))

    def delete_project(self, project_id: str) -> None:
        self._projects.pop(project_id, None)

    def search(
        self,
        project_id: str,
        query: str,
        *,
        top_k: int = 20,
        filters: RetrievalFilters | None = None,
    ) -> list[tuple[DocumentChunk, float]]:
        """Search chunks inside project_id matching optional metadata filters."""
        entry = self._projects.get(project_id)
        if entry is None:
            return []
        chunks, bm25 = entry
        q_tokens = tokenize_for_search(query)
        if not q_tokens:
            return []
        scores = bm25.get_scores(q_tokens)

        ranked: list[tuple[DocumentChunk, float]] = []
        for chunk, score in zip(chunks, scores):
            if score <= 0.0:
                continue
            if chunk_matches_filters(chunk, project_id, filters):
                ranked.append((chunk, float(score)))

        ranked.sort(key=lambda item: (-item[1], item[0].chunk_id))
        return ranked[:top_k]
