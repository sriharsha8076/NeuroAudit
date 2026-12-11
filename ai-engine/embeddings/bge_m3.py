"""BGE-M3 dense embedder and fast deterministic offline dense embedder."""

from __future__ import annotations

import hashlib
import importlib.util
import re
from typing import Protocol, Sequence

import numpy as np

from config import Settings, get_settings

BGE_M3_DIMENSION = 1024

_CAMEL_RE = re.compile(r"([a-z0-9])([A-Z])")
_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+")

_STEM_SUFFIXES = (
    "implementation",
    "implement",
    "consumers",
    "consumer",
    "consuming",
    "consumes",
    "consumed",
    "producers",
    "producer",
    "producing",
    "produces",
    "produced",
    "listeners",
    "listener",
    "listening",
    "billings",
    "billing",
    "billed",
)

_LIGHT_SYNONYMS: dict[str, tuple[str, ...]] = {
    "listener": ("consumer", "subscribe", "kafkalistener"),
    "consumes": ("consumer", "listener"),
    "consumed": ("consumer", "listener"),
    "consumer": ("listener", "kafkalistener"),
    "produces": ("producer", "publish", "kafkatemplate"),
    "producer": ("publish", "emit", "kafkatemplate"),
    "implementation": ("service", "method", "class", "handler"),
}


def tokenize_for_search(text: str) -> list[str]:
    """Tokenize Java/config text into lowercase, subword, stem, and semantic tokens."""
    tokens: list[str] = []
    for raw in _TOKEN_RE.findall(text):
        low = raw.lower()
        tokens.append(low)
        split = _CAMEL_RE.sub(r"\1_\2", raw)
        parts = [p.lower() for p in re.split(r"[_\-.]+", split) if p]
        if len(parts) > 1:
            tokens.extend(parts)

    expanded: list[str] = []
    for tok in tokens:
        expanded.append(tok)
        for pref in ("consum", "produc", "listen", "implement", "bill", "charg"):
            if tok.startswith(pref) and len(tok) > len(pref):
                expanded.append(pref)
        if tok in _LIGHT_SYNONYMS:
            expanded.extend(_LIGHT_SYNONYMS[tok])
    return expanded


class Embedder(Protocol):
    """Protocol implemented by NeuroAudit embedding backends."""

    @property
    def dimension(self) -> int: ...

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


class BgeM3Embedder:
    """BGE-M3 dense embedder (1024-dim) backed by FlagEmbedding or sentence-transformers."""

    def __init__(self, model_name: str = "BAAI/bge-m3", device: str | None = None) -> None:
        self.model_name = model_name
        self.device = device
        self._model = None
        self._backend_kind: str | None = None

    @property
    def dimension(self) -> int:
        return BGE_M3_DIMENSION

    def _load(self) -> None:
        if self._model is not None:
            return
        if importlib.util.find_spec("FlagEmbedding") is not None:
            from FlagEmbedding import BGEM3FlagModel  # type: ignore

            self._model = BGEM3FlagModel(self.model_name, use_fp16=False)
            self._backend_kind = "flagembedding"
            return

        if importlib.util.find_spec("sentence_transformers") is not None:
            from sentence_transformers import SentenceTransformer  # type: ignore

            kwargs = {"device": self.device} if self.device else {}
            self._model = SentenceTransformer(self.model_name, **kwargs)
            self._backend_kind = "sentence_transformers"
            return

        raise RuntimeError(
            "Neither FlagEmbedding nor sentence_transformers is installed for BgeM3Embedder."
        )

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        self._load()
        if self._backend_kind == "flagembedding":
            out = self._model.encode(list(texts), return_dense=True, return_sparse=False)  # type: ignore[union-attr]
            vecs = np.asarray(out["dense_vecs"], dtype=np.float32)
        else:
            vecs = np.asarray(
                self._model.encode(list(texts), normalize_embeddings=True),  # type: ignore[union-attr]
                dtype=np.float32,
            )
        norms = np.linalg.norm(vecs, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        vecs = vecs / norms
        return vecs.tolist()

    def embed_query(self, text: str) -> list[float]:
        return self.embed_documents([text])[0]


class LocalSemanticEmbedder:
    """Fast deterministic 1024-dim hashed subword embedder for offline/unit tests."""

    def __init__(self, dim: int = BGE_M3_DIMENSION) -> None:
        self._dim = dim

    @property
    def dimension(self) -> int:
        return self._dim

    def _encode_one(self, text: str) -> list[float]:
        vec = np.zeros(self._dim, dtype=np.float32)
        tokens = tokenize_for_search(text)
        features = list(tokens) + [f"{tokens[i]}_{tokens[i + 1]}" for i in range(len(tokens) - 1)]
        for feat in features:
            digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
            h = int.from_bytes(digest, "little")
            idx = h % self._dim
            sign = 1.0 if ((h >> 17) & 1) == 0 else -1.0
            weight = 1.5 if "_" in feat else 1.0
            vec[idx] += sign * weight
        norm = float(np.linalg.norm(vec))
        if norm > 0.0:
            vec /= norm
        else:
            vec[0] = 1.0
        return vec.tolist()

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._encode_one(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._encode_one(text)


def get_embedder(settings: Settings | None = None) -> Embedder:
    """Return configured embedder backend ('bge-m3', 'local', or 'auto')."""
    cfg = settings or get_settings()
    backend = cfg.embedding_backend.lower().strip()

    if backend == "bge-m3":
        return BgeM3Embedder(model_name=cfg.embedding_model)
    if backend == "local":
        return LocalSemanticEmbedder()

    # Auto mode: use BGE-M3 if ML library is installed in this env, else LocalSemanticEmbedder.
    if (
        importlib.util.find_spec("FlagEmbedding") is not None
        or importlib.util.find_spec("sentence_transformers") is not None
    ):
        return BgeM3Embedder(model_name=cfg.embedding_model)
    return LocalSemanticEmbedder()
