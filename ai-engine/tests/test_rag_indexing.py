"""Tests for RAG chunking, BGE-M3 adapter, Qdrant + BM25 RRF retrieval, filters, and project isolation."""

from pathlib import Path
import subprocess
import sys
import types

from fastapi.testclient import TestClient
import numpy as np

from config import Settings
from embeddings.bge_m3 import BGE_M3_DIMENSION, BgeM3Embedder, LocalSemanticEmbedder, get_embedder
from ingestion.ingestor import ingest_directory
from main import app, get_hybrid_retriever
from project_intelligence import extract_project_model
from retrieval import HybridRetriever, RetrievalFilters, chunk_inventory

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_CHARGESPHERE = REPO_ROOT / "demo" / "chargesphere"


def _archive_subdir(ref_spec: str) -> bytes:
    proc = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "archive", "--format=zip", ref_spec],
        capture_output=True,
        check=True,
    )
    return proc.stdout


def test_chunker_splits_code_by_method_class_and_yaml_by_key_block() -> None:
    inventory = ingest_directory(
        DEMO_CHARGESPHERE, source_ref="demo/chargesphere", project_id="chunk-test"
    )
    model = extract_project_model(inventory)
    chunks = chunk_inventory(inventory, project_id="chunk-test", project_model=model)

    kinds = {c.chunk_kind for c in chunks}
    assert {"class", "method", "config_block", "pom", "markdown_section"} <= kinds

    listener_methods = [
        c
        for c in chunks
        if c.file_name == "EnergyConsumedListener.java" and c.chunk_kind == "method"
    ]
    assert len(listener_methods) == 1
    lm = listener_methods[0]
    assert lm.service == "billing-service"
    assert lm.symbol_name == "EnergyConsumedListener.onEnergyConsumed"
    assert lm.line_start >= 1 and lm.line_end >= lm.line_start
    assert "EnergyConsumedEvent" in lm.events
    assert "energy.consumed" in lm.events
    assert "energy" in lm.fields

    yaml_blocks = [
        c
        for c in chunks
        if c.file_path == "billing-service/src/main/resources/application.yml"
        and c.chunk_kind == "config_block"
    ]
    assert {b.symbol_name for b in yaml_blocks} >= {"server", "spring", "chargesphere"}


def test_hybrid_retrieval_returns_billing_listener_in_top_3() -> None:
    inventory = ingest_directory(
        DEMO_CHARGESPHERE, source_ref="demo/chargesphere", project_id="proj-demo"
    )
    model = extract_project_model(inventory)

    retriever = HybridRetriever(embedder=LocalSemanticEmbedder())
    indexed = retriever.index_project("proj-demo", inventory, project_model=model)
    assert len(indexed) > 10

    hits = retriever.search("proj-demo", "energy consumer implementation", top_k=3)
    assert len(hits) == 3
    top3_files = [h.chunk.file_name for h in hits]
    assert "EnergyConsumedListener.java" in top3_files
    # Verify both dense and sparse scores contribute via RRF
    listener_hit = next(h for h in hits if h.chunk.file_name == "EnergyConsumedListener.java")
    assert listener_hit.score > 0.0
    assert listener_hit.dense_rank is not None
    assert listener_hit.bm25_rank is not None


def test_metadata_filters_and_strict_project_isolation(tmp_path: Path) -> None:
    # Project A: ChargeSphere
    inv_a = ingest_directory(DEMO_CHARGESPHERE, source_ref="chargesphere", project_id="proj-a")
    model_a = extract_project_model(inv_a)

    # Project B: Unrelated warehouse service
    repo_b = tmp_path / "warehouse-app"
    (repo_b / "inventory-service" / "src" / "main" / "java" / "com" / "acme" / "inv").mkdir(
        parents=True
    )
    (repo_b / "inventory-service" / "pom.xml").write_text(
        "<project><modelVersion>4.0.0</modelVersion>"
        "<groupId>com.acme</groupId><artifactId>inventory-service</artifactId><version>1.0.0</version></project>",
        encoding="utf-8",
    )
    (
        repo_b
        / "inventory-service/src/main/java/com/acme/inv/WarehouseStockConsumer.java"
    ).write_text(
        "package com.acme.inv;\n"
        "public class WarehouseStockConsumer {\n"
        "  public void reserveWidgets(int quantity) {\n"
        "    System.out.println(quantity);\n"
        "  }\n"
        "}\n",
        encoding="utf-8",
    )
    inv_b = ingest_directory(repo_b, source_ref="warehouse", project_id="proj-b")
    model_b = extract_project_model(inv_b)

    retriever = HybridRetriever(embedder=LocalSemanticEmbedder())
    retriever.index_project("proj-a", inv_a, project_model=model_a)
    retriever.index_project("proj-b", inv_b, project_model=model_b)

    # Isolation checks
    b_hits_for_energy = retriever.search("proj-b", "energy consumer implementation", top_k=5)
    assert all(h.chunk.project_id == "proj-b" for h in b_hits_for_energy)
    assert not any("EnergyConsumedListener" in h.chunk.file_path for h in b_hits_for_energy)

    a_hits_for_warehouse = retriever.search("proj-a", "reserveWidgets warehouse", top_k=5)
    assert all(h.chunk.project_id == "proj-a" for h in a_hits_for_warehouse)
    assert not any("WarehouseStockConsumer" in h.chunk.file_path for h in a_hits_for_warehouse)

    assert retriever.search("proj-nonexistent", "energy consumer implementation", top_k=5) == []

    # Metadata filters (service, file, event, field)
    svc_hits = retriever.search(
        "proj-a",
        "energy",
        top_k=10,
        filters=RetrievalFilters(service="charging-service"),
    )
    assert svc_hits and all(h.chunk.service == "charging-service" for h in svc_hits)

    file_hits = retriever.search(
        "proj-a",
        "energy",
        top_k=10,
        filters=RetrievalFilters(file="EnergyConsumedListener.java"),
    )
    assert file_hits and all(h.chunk.file_name == "EnergyConsumedListener.java" for h in file_hits)

    event_hits = retriever.search(
        "proj-a",
        "billing",
        top_k=10,
        filters=RetrievalFilters(event="energy.consumed"),
    )
    assert event_hits and all("energy.consumed" in h.chunk.events for h in event_hits)

    field_hits = retriever.search(
        "proj-a",
        "billing",
        top_k=10,
        filters=RetrievalFilters(field="energy"),
    )
    assert field_hits and all("energy" in h.chunk.fields for h in field_hits)


def test_rag_endpoints_index_zip_and_query_top_3() -> None:
    test_retriever = HybridRetriever(embedder=LocalSemanticEmbedder())
    app.dependency_overrides[get_hybrid_retriever] = lambda: test_retriever
    try:
        client = TestClient(app)
        bug_zip = _archive_subdir("bug/unit-mismatch:demo/chargesphere")
        idx_resp = client.post(
            "/rag/index/zip",
            files={"file": ("chargesphere-bug.zip", bug_zip, "application/zip")},
            data={"project_id": "api-proj-1"},
        )
        assert idx_resp.status_code == 200
        assert idx_resp.json()["chunks_indexed"] > 10

        q_resp = client.post(
            "/rag/query",
            json={
                "project_id": "api-proj-1",
                "query": "energy consumer implementation",
                "top_k": 3,
            },
        )
        assert q_resp.status_code == 200
        results = q_resp.json()["results"]
        assert len(results) == 3
        assert any(r["chunk"]["file_name"] == "EnergyConsumedListener.java" for r in results)

        # Cross-project query via API must return zero results
        iso_resp = client.post(
            "/rag/query",
            json={
                "project_id": "other-user-proj",
                "query": "energy consumer implementation",
                "top_k": 3,
            },
        )
        assert iso_resp.status_code == 200
        assert iso_resp.json()["results"] == []
    finally:
        app.dependency_overrides.clear()


def test_bge_m3_embedder_adapter_normalizes_1024_dim_vectors(monkeypatch) -> None:
    fake_mod = types.ModuleType("FlagEmbedding")

    class FakeBGEM3FlagModel:
        def __init__(self, model_name: str, use_fp16: bool = False) -> None:
            self.model_name = model_name

        def encode(self, texts, return_dense=True, return_sparse=False):
            arr = np.ones((len(texts), BGE_M3_DIMENSION), dtype=np.float32) * 3.0
            return {"dense_vecs": arr}

    fake_mod.BGEM3FlagModel = FakeBGEM3FlagModel
    monkeypatch.setitem(sys.modules, "FlagEmbedding", fake_mod)
    monkeypatch.setattr(
        "embeddings.bge_m3.importlib.util.find_spec",
        lambda name: object() if name == "FlagEmbedding" else None,
    )

    embedder = get_embedder(Settings(EMBEDDING_BACKEND="bge-m3", EMBEDDING_MODEL="BAAI/bge-m3"))
    assert isinstance(embedder, BgeM3Embedder)
    assert embedder.dimension == 1024
    vec = embedder.embed_query("energy consumer implementation")
    assert len(vec) == 1024
    assert np.isclose(np.linalg.norm(vec), 1.0, atol=1e-4)
