"""Cross-encoder reranker (`BAAI/bge-reranker-base` + deterministic offline fallback)."""

from __future__ import annotations

import importlib.util
import math
import re
from typing import Protocol, Sequence

from config import Settings, get_settings
from embeddings.bge_m3 import tokenize_for_search
from retrieval.models import RetrievedChunk

_PHRASE_CLEAN_RE = re.compile(r"[A-Za-z0-9_.-]+")


class Reranker(Protocol):
    """Protocol implemented by cross-encoder rerankers."""

    def score_pairs(self, query: str, documents: Sequence[str]) -> list[float]: ...

    def rerank(
        self,
        query: str,
        hits: Sequence[RetrievedChunk],
        *,
        top_k: int | None = None,
    ) -> list[RetrievedChunk]: ...


def _rerank_with_scores(
    hits: Sequence[RetrievedChunk],
    scores: Sequence[float],
    *,
    top_k: int | None = None,
) -> list[RetrievedChunk]:
    scored: list[RetrievedChunk] = []
    for hit, ce_score in zip(hits, scores):
        updated = hit.model_copy(
            update={
                "rerank_score": float(ce_score),
                # Blend normalized cross-encoder score with initial RRF signal for deterministic ties.
                "score": float(ce_score) + 0.05 * hit.score,
            }
        )
        scored.append(updated)
    scored.sort(key=lambda h: (-(h.rerank_score or 0.0), -h.score, h.chunk.chunk_id))
    return scored[:top_k] if top_k is not None else scored


class BgeCrossEncoderReranker:
    """Cross-encoder reranker backed by `FlagEmbedding.FlagReranker` or `sentence_transformers.CrossEncoder`."""

    def __init__(self, model_name: str = "BAAI/bge-reranker-base", device: str | None = None) -> None:
        self.model_name = model_name
        self.device = device
        self._model = None
        self._backend_kind: str | None = None

    def _load(self) -> None:
        if self._model is not None:
            return
        if importlib.util.find_spec("FlagEmbedding") is not None:
            from FlagEmbedding import FlagReranker  # type: ignore

            self._model = FlagReranker(self.model_name, use_fp16=False)
            self._backend_kind = "flagembedding"
            return

        if importlib.util.find_spec("sentence_transformers") is not None:
            from sentence_transformers import CrossEncoder  # type: ignore

            kwargs = {"device": self.device} if self.device else {}
            self._model = CrossEncoder(self.model_name, **kwargs)
            self._backend_kind = "sentence_transformers"
            return

        raise RuntimeError(
            "Neither FlagEmbedding nor sentence_transformers is installed for BgeCrossEncoderReranker."
        )

    def score_pairs(self, query: str, documents: Sequence[str]) -> list[float]:
        if not documents:
            return []
        self._load()
        pairs = [[query, doc] for doc in documents]
        if self._backend_kind == "flagembedding":
            raw = self._model.compute_score(pairs, normalize=True)  # type: ignore[union-attr]
        else:
            raw = self._model.predict(pairs)  # type: ignore[union-attr]
        if isinstance(raw, (int, float)):
            return [float(raw)]
        return [float(x) for x in raw]

    def rerank(
        self,
        query: str,
        hits: Sequence[RetrievedChunk],
        *,
        top_k: int | None = None,
    ) -> list[RetrievedChunk]:
        if not hits:
            return []
        scores = self.score_pairs(query, [h.chunk.text for h in hits])
        return _rerank_with_scores(hits, scores, top_k=top_k)


class LocalCrossEncoderReranker:
    """Deterministic cross-attention heuristic reranker modeling query-passage proximity and phrases."""

    @staticmethod
    def _sigmoid(x: float) -> float:
        clamped = max(-20.0, min(20.0, x))
        return 1.0 / (1.0 + math.exp(-clamped))

    def _score_one(self, query: str, document: str) -> float:
        q_raw_tokens = [t.lower() for t in _PHRASE_CLEAN_RE.findall(query) if len(t) >= 2]
        q_unique = list(dict.fromkeys(q_raw_tokens))
        q_search = set(tokenize_for_search(query))
        if not q_unique and not q_search:
            return 0.5

        doc_low = document.lower()
        doc_lines = document.splitlines() or [document]

        # 1. Coverage of distinct query terms in the passage.
        matched_terms = sum(1 for t in q_unique if t in doc_low)
        coverage = matched_terms / max(1, len(q_unique))

        # 2. Tight single-line co-occurrence (query terms interacting on the same code/config line).
        best_line_density = 0.0
        for line in doc_lines:
            l_low = line.lower()
            line_hits = sum(1 for t in q_unique if t in l_low)
            if line_hits:
                best_line_density = max(best_line_density, line_hits / max(1, len(q_unique)))

        # 3. Adjacent query bigram phrase matches (cross-token ordering sensitivity).
        bigram_bonus = 0.0
        if len(q_raw_tokens) >= 2:
            pairs = [f"{q_raw_tokens[i]} {q_raw_tokens[i + 1]}" for i in range(len(q_raw_tokens) - 1)]
            bigram_hits = sum(1 for bg in pairs if bg in doc_low)
            bigram_bonus = bigram_hits / len(pairs)

        # 4. Stemmed/camelCase overlap via tokenize_for_search.
        doc_search = set(tokenize_for_search(document))
        sym_overlap = len(q_search & doc_search) / max(1, len(q_search))

        raw_logit = (
            -2.0
            + 2.8 * coverage
            + 2.4 * best_line_density
            + 1.8 * bigram_bonus
            + 1.4 * sym_overlap
        )
        return round(self._sigmoid(raw_logit), 6)

    def score_pairs(self, query: str, documents: Sequence[str]) -> list[float]:
        return [self._score_one(query, doc) for doc in documents]

    def rerank(
        self,
        query: str,
        hits: Sequence[RetrievedChunk],
        *,
        top_k: int | None = None,
    ) -> list[RetrievedChunk]:
        if not hits:
            return []
        scores = self.score_pairs(query, [h.chunk.text for h in hits])
        return _rerank_with_scores(hits, scores, top_k=top_k)


def get_reranker(settings: Settings | None = None) -> Reranker:
    """Return configured cross-encoder reranker ('bge-reranker', 'local', or 'auto')."""
    cfg = settings or get_settings()
    backend = cfg.reranker_backend.lower().strip()

    if backend == "bge-reranker":
        return BgeCrossEncoderReranker(model_name=cfg.reranker_model)
    if backend == "local":
        return LocalCrossEncoderReranker()

    if (
        importlib.util.find_spec("FlagEmbedding") is not None
        or importlib.util.find_spec("sentence_transformers") is not None
    ):
        return BgeCrossEncoderReranker(model_name=cfg.reranker_model)
    return LocalCrossEncoderReranker()
