"""Embedding backends for NeuroAudit (BGE-M3 with lightweight local fallback)."""

from embeddings.bge_m3 import (
    BgeM3Embedder,
    Embedder,
    LocalSemanticEmbedder,
    get_embedder,
)

__all__ = [
    "BgeM3Embedder",
    "Embedder",
    "LocalSemanticEmbedder",
    "get_embedder",
]
