"""Tests for S16: Cross-encoder reranker, query rewriting, and contextual compression."""

from __future__ import annotations

import subprocess
import sys
import types
from pathlib import Path

from fastapi.testclient import TestClient

from config import Settings
from detection.models import CandidateFinding, FindingEvidence
from embeddings.bge_m3 import LocalSemanticEmbedder
from ingestion.ingestor import ingest_directory
from main import app, get_hybrid_retriever
from project_intelligence import extract_project_model
from retrieval import (
    BgeCrossEncoderReranker,
    ContextualCompressor,
    DocumentChunk,
    HybridRetriever,
    LocalCrossEncoderReranker,
    RagQueryRewriter,
    RetrievedChunk,
    get_reranker,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_CHARGESPHERE = REPO_ROOT / "demo" / "chargesphere"


def test_cross_encoder_reranker_reorders_by_tight_phrase_interaction() -> None:
    """Cross-encoder promotes tightly interacting evidence over scattered keyword decoy."""
    decoy = RetrievedChunk(
        chunk=DocumentChunk(
            chunk_id="decoy-1",
            project_id="p1",
            pipeline="business",
            service="docs",
            file_path="README.md",
            file_name="README.md",
            line_start=1,
            line_end=15,
            chunk_kind="markdown_section",
            text=(
                "General architecture notes.\n"
                "Line A mentions unit conversions.\n"
                "Line B later talks about completely unrelated tariff plans.\n"
                "Line C mentions kWh separately."
            ),
        ),
        score=0.090,  # Higher initial RRF score
    )
    target = RetrievedChunk(
        chunk=DocumentChunk(
            chunk_id="target-1",
            project_id="p1",
            pipeline="code",
            service="billing-service",
            file_path="billing-service/BillingService.java",
            file_name="BillingService.java",
            line_start=40,
            line_end=48,
            chunk_kind="method",
            symbol_name="BillingService.processEnergyConsumed",
            text=(
                "public BillingRecord processEnergyConsumed(EnergyConsumedEvent event) {\n"
                "    // Convert kWh energy to tariff total.\n"
                "    BigDecimal totalCost = event.getEnergy().multiply(ratePerKwh);\n"
                "}"
            ),
        ),
        score=0.045,  # Lower initial RRF score
    )

    reranker = LocalCrossEncoderReranker()
    ranked = reranker.rerank("kWh energy tariff total", [decoy, target], top_k=2)

    assert len(ranked) == 2
    assert ranked[0].chunk.chunk_id == "target-1"
    assert ranked[0].rerank_score is not None and ranked[1].rerank_score is not None
    assert ranked[0].rerank_score > ranked[1].rerank_score


def test_bge_reranker_adapter_with_mocked_flag_embedding(monkeypatch) -> None:
    """Verify BgeCrossEncoderReranker integrates cleanly with FlagReranker (`BAAI/bge-reranker-base`)."""
    fake_mod = types.ModuleType("FlagEmbedding")
    captured_pairs: list[list[str]] = []

    class FakeFlagReranker:
        def __init__(self, model_name: str, use_fp16: bool = False) -> None:
            self.model_name = model_name

        def compute_score(self, pairs, normalize: bool = True):
            captured_pairs.extend(pairs)
            assert normalize is True
            return [0.22, 0.94]

    fake_mod.FlagReranker = FakeFlagReranker
    monkeypatch.setitem(sys.modules, "FlagEmbedding", fake_mod)
    monkeypatch.setattr(
        "retrieval.reranker.importlib.util.find_spec",
        lambda name: object() if name == "FlagEmbedding" else None,
    )

    reranker = get_reranker(
        Settings(RERANKER_BACKEND="bge-reranker", RERANKER_MODEL="BAAI/bge-reranker-base")
    )
    assert isinstance(reranker, BgeCrossEncoderReranker)
    scores = reranker.score_pairs("refund <= captured invariant", ["doc A", "doc B"])
    assert scores == [0.22, 0.94]
    assert len(captured_pairs) == 2


def test_query_rewriter_expands_domain_terms_and_findings() -> None:
    """Query rewriter expands domain abbreviations/synonyms and S13 findings into multi-angle queries."""
    rewriter = RagQueryRewriter()

    res_unit = rewriter.rewrite_query("why billing wrong for Wh unit mismatch", field="energy")
    assert len(res_unit.rewritten_queries) >= 2
    assert "energy unit conversion" in res_unit.applied_expansions
    assert any("tariff" in q and "energy" in q for q in res_unit.rewritten_queries)

    res_tz = rewriter.rewrite_query("timezone UTC vs IST offset in SettlementService")
    assert "timezone alignment" in res_tz.applied_expansions
    assert any("ZoneOffset" in q or "Asia/Kolkata" in q for q in res_tz.rewritten_queries)

    finding = CandidateFinding(
        id="NA-1234",
        project_id="p1",
        status="CANDIDATE",
        category="CURRENCY_MISMATCH",
        severity="CRITICAL",
        services=["billing-service", "settlement-service"],
        event="PaymentCapturedEvent",
        topic="payment.captured",
        field="amount",
        producer_unit="paise",
        consumer_unit="rupees",
        title="paise vs rupees",
        summary="scale 100x",
        evidence=[
            FindingEvidence(
                file_path="SettlementService.java",
                line_start=28,
                line_end=58,
                service="settlement-service",
                role="consumer",
                source_kind="constant",
                detail="EXPECTED_CURRENCY_UNIT=rupees",
            )
        ],
    )
    f_queries = rewriter.rewrite_finding(finding)
    assert len(f_queries) == 3
    assert any("paise" in q and "billing-service" in q for q in f_queries)
    assert any("currency mismatch" in q for q in f_queries)


def test_contextual_compressor_preserves_line_ranges_and_reduces_size() -> None:
    """Contextual compressor distills large classes into compact line-numbered excerpts."""
    body_lines = [f"    // filler boilerplate line {i}" for i in range(1, 25)]
    body_lines[10] = "    BigDecimal nextRefundTotal = existing.refundedPaise().add(refundAmount);"
    body_lines[11] = "    if (nextRefundTotal.compareTo(capturedAmount) > 0) {"
    body_lines[12] = '        throw new IllegalArgumentException("Business invariant violated: refund <= captured");'
    body_lines[13] = "    }"

    chunk = DocumentChunk(
        chunk_id="c-comp-1",
        project_id="p1",
        pipeline="code",
        service="settlement-service",
        file_path="settlement-service/SettlementService.java",
        file_name="SettlementService.java",
        line_start=80,
        line_end=80 + len(body_lines) - 1,
        chunk_kind="method",
        symbol_name="SettlementService.processRefundRequested",
        text="[settlement-service | settlement-service/SettlementService.java | method]\n"
        + "\n".join(body_lines),
    )
    hit = RetrievedChunk(chunk=chunk, score=0.88)

    compressor = ContextualCompressor(context_lines=1, max_chars_per_chunk=320, max_total_chars=600)
    compressed_items, ratio = compressor.compress([hit], "refundAmount compareTo capturedAmount invariant")

    assert len(compressed_items) == 1
    item = compressed_items[0]
    assert item.compressed_chars < item.original_chars
    assert 0.0 < ratio < 1.0
    assert item.original_line_start <= item.compressed_line_start <= item.compressed_line_end <= item.original_line_end
    assert "compareTo(capturedAmount)" in item.compressed_text
    assert f"L{80 + 11}:" in item.compressed_text


def test_advanced_rag_pipeline_and_fastapi_endpoints() -> None:
    """Exercise S16 rewrite -> route -> rerank -> compress flow locally and through FastAPI."""
    cfg = Settings(
        QDRANT_LOCATION=":memory:",
        EMBEDDING_BACKEND="local",
        NEO4J_BACKEND="memory",
        RERANKER_BACKEND="local",
    )
    test_retriever = HybridRetriever(embedder=LocalSemanticEmbedder(), settings=cfg)
    app.dependency_overrides[get_hybrid_retriever] = lambda: test_retriever
    try:
        inv = ingest_directory(DEMO_CHARGESPHERE, source_ref="demo/chargesphere", project_id="s16-proj")
        model = extract_project_model(inv)
        test_retriever.index_project("s16-proj", inv, project_model=model)

        adv = test_retriever.search_advanced(
            "s16-proj",
            "refundAmount capturedAmount invariant in SettlementService",
            top_k=4,
            expand_graph=True,
        )
        assert adv.rewrite is not None and len(adv.rewrite.rewritten_queries) >= 1
        assert adv.route is not None
        assert len(adv.results) >= 1
        assert all(r.rerank_score is not None for r in adv.results)
        assert len(adv.compressed_context) >= 1
        assert adv.compression_ratio is not None and adv.compression_ratio <= 1.0

        client = TestClient(app)

        rw_resp = client.post(
            "/rag/rewrite",
            json={"query": "paise rupees currency mismatch", "event": "payment.captured"},
        )
        assert rw_resp.status_code == 200
        assert "currency unit conversion" in rw_resp.json()["applied_expansions"]

        zip_bytes = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "archive", "--format=zip", "main:demo/chargesphere"],
            capture_output=True,
            check=True,
        ).stdout
        assert client.post(
            "/rag/index/zip",
            files={"file": ("chargesphere.zip", zip_bytes, "application/zip")},
            data={"project_id": "s16-api"},
        ).status_code == 200

        adv_resp = client.post(
            "/rag/advanced-query",
            json={
                "project_id": "s16-api",
                "query": "energy unit conversion consumer listener",
                "top_k": 3,
                "expand_graph": True,
            },
        )
        assert adv_resp.status_code == 200
        body = adv_resp.json()
        assert body["rewrite"] is not None
        assert body["route"] is not None
        assert len(body["results"]) == 3
        assert all(r["rerank_score"] is not None for r in body["results"])
        assert len(body["compressed_context"]) >= 1
        assert body["graph_expansion"] is not None

        # Project isolation still enforced end-to-end.
        iso = client.post(
            "/rag/advanced-query",
            json={"project_id": "s16-wrong-proj", "query": "energy consumer", "top_k": 3},
        )
        assert iso.status_code == 200
        assert iso.json()["results"] == []
    finally:
        app.dependency_overrides.clear()
