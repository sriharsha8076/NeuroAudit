"""Tests for S17: LangGraph investigation agent with state, retries, and execution trace."""

from __future__ import annotations

import subprocess
from pathlib import Path

from fastapi.testclient import TestClient

from agents import (
    CitationRef,
    ClaimWithCitation,
    DiagnosisOutput,
    LangGraphInvestigationWorkflow,
    SuggestedFix,
)
from config import Settings
from embeddings import LocalSemanticEmbedder
from main import (
    app,
    get_hybrid_retriever,
    get_llm_dependency,
    get_sandbox_runner_dependency,
)
from retrieval import HybridRetriever

REPO_ROOT = Path(__file__).resolve().parents[2]


def _archive_bug_zip(branch: str = "bug/unit-mismatch") -> bytes:
    proc = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "archive", "--format=zip", f"{branch}:demo/chargesphere"],
        capture_output=True,
        check=True,
    )
    return proc.stdout


def _grounded_diagnosis() -> DiagnosisOutput:
    return DiagnosisOutput(
        what=ClaimWithCitation(
            claim="charging-service emits energy in Wh while billing-service expects kWh (1000x mismatch).",
            citations=[
                CitationRef(
                    file_path="charging-service/src/main/java/com/chargesphere/charging/kafka/ChargingEventProducer.java",
                    line_start=22,
                    line_end=22,
                ),
                CitationRef(
                    file_path="billing-service/src/main/java/com/chargesphere/billing/service/BillingService.java",
                    line_start=29,
                    line_end=29,
                ),
            ],
        ),
        origin=ClaimWithCitation(
            claim="ChargingEventProducer sets unit='Wh' when creating EnergyConsumedEvent.",
            citations=[
                CitationRef(
                    file_path="charging-service/src/main/java/com/chargesphere/charging/kafka/ChargingEventProducer.java",
                    line_start=22,
                    line_end=22,
                )
            ],
        ),
        impact=ClaimWithCitation(
            claim="BillingService bills 25000 Wh as 25000 kWh, multiplying cost by 1000x without throwing.",
            citations=[
                CitationRef(
                    file_path="billing-service/src/main/java/com/chargesphere/billing/service/BillingService.java",
                    line_start=29,
                    line_end=29,
                )
            ],
        ),
        why=ClaimWithCitation(
            claim="Producer and consumer DTOs do not enforce unit conversion across topic energy.consumed.",
            citations=[
                CitationRef(
                    file_path="charging-service/src/main/java/com/chargesphere/charging/event/EnergyConsumedEvent.java",
                    line_start=15,
                    line_end=15,
                )
            ],
        ),
        fix=SuggestedFix(
            summary="Normalize Wh to kWh in BillingService (requires human approval before modifying code).",
            steps=["Divide Wh value by 1000 before applying tariff"],
            target_files=[
                "billing-service/src/main/java/com/chargesphere/billing/service/BillingService.java"
            ],
            requires_human_approval=True,
            citations=[
                CitationRef(
                    file_path="billing-service/src/main/java/com/chargesphere/billing/service/BillingService.java",
                    line_start=29,
                    line_end=29,
                )
            ],
        ),
        confidence=0.95,
    )


def _hallucinated_diagnosis() -> DiagnosisOutput:
    bad = _grounded_diagnosis().model_copy(deep=True)
    bad.what.citations = [
        CitationRef(file_path="nonexistent/GhostFile.java", line_start=999, line_end=1010)
    ]
    return bad


def _new_retriever() -> HybridRetriever:
    cfg = Settings(
        QDRANT_LOCATION=":memory:",
        EMBEDDING_BACKEND="local",
        NEO4J_BACKEND="memory",
        RERANKER_BACKEND="local",
    )
    return HybridRetriever(embedder=LocalSemanticEmbedder(), settings=cfg)


def test_langgraph_end_to_end_workflow_with_trace_and_state() -> None:
    """Executes all 8 workflow nodes cleanly and records structured state and trace."""
    class StubLLM:
        def __init__(self) -> None:
            self.prompts: list[str] = []

        def generate_diagnosis(self, system_prompt: str, user_prompt: str) -> DiagnosisOutput:
            self.prompts.append(user_prompt)
            return _grounded_diagnosis()

    llm = StubLLM()
    retriever = _new_retriever()
    sandbox_calls: list[list[str]] = []

    def fake_sandbox(cmd: list[str], timeout: int) -> tuple[int, str, str, bool]:
        sandbox_calls.append(cmd)
        return (0, "NEUROAUDIT_SANDBOX_RESULT={\"reproduced\": true}\n1 passed", "", False)

    wf = LangGraphInvestigationWorkflow(
        retriever=retriever,
        llm_client=llm,
        max_retries=2,
        sandbox_runner=fake_sandbox,
    )
    res = wf.run(project_id="lg-e2e", zip_bytes=_archive_bug_zip())

    trace_nodes = [step.node for step in res.trace]
    assert trace_nodes == [
        "detect",
        "rewrite",
        "retrieve",
        "expand_graph",
        "rerank",
        "diagnose",
        "generate_test",
        "verify",
    ]
    assert all(step.status == "ok" for step in res.trace)
    assert res.final_status == "VERIFIED"
    assert res.finding.status == "VERIFIED"
    assert res.retries_used == 0
    assert res.rewritten_queries
    assert res.route is not None
    assert res.graph_expansion is not None
    assert res.impact_analysis is not None
    assert "billing-service" in res.impact_analysis.affected_services
    assert res.reranked_chunk_ids
    assert res.compressed_context
    assert res.diagnosis is not None and res.diagnosis.status == "VERIFIED"
    assert res.generated_test is not None
    assert res.verification is not None and res.verification.reproduced is True
    assert len(sandbox_calls) == 1
    assert "--network=none" in sandbox_calls[0]
    assert "GRAPH_IMPACT_SUMMARY" in llm.prompts[0]


def test_langgraph_retries_on_citation_failure_and_sandbox_timeout() -> None:
    """Verify conditional retry edges loop back on citation validation error and sandbox timeout."""
    class FlakyLLM:
        def __init__(self) -> None:
            self.calls = 0

        def generate_diagnosis(self, system_prompt: str, user_prompt: str) -> DiagnosisOutput:
            self.calls += 1
            if self.calls == 1:
                # 1st attempt fails citation validator -> triggers retry_retrieve loop.
                return _hallucinated_diagnosis()
            assert "PREVIOUS_VALIDATION_ERROR" in user_prompt
            return _grounded_diagnosis()

    verify_calls = 0

    def flaky_sandbox(cmd: list[str], timeout: int) -> tuple[int, str, str, bool]:
        nonlocal verify_calls
        verify_calls += 1
        if verify_calls == 1:
            return (-1, "", "container timed out", True)
        return (0, "1 passed", "", False)

    wf = LangGraphInvestigationWorkflow(
        retriever=_new_retriever(),
        llm_client=FlakyLLM(),
        max_retries=2,
        sandbox_runner=flaky_sandbox,
    )
    res = wf.run(project_id="lg-retry", zip_bytes=_archive_bug_zip())

    trace_seq = [(s.node, s.attempt, s.status) for s in res.trace]
    assert ("diagnose", 1, "retry") in trace_seq
    assert ("retrieve", 2, "ok") in trace_seq
    assert ("diagnose", 2, "ok") in trace_seq
    assert ("verify", 1, "retry") in trace_seq
    assert ("verify", 2, "ok") in trace_seq
    assert res.retries_used == 2
    assert res.final_status == "VERIFIED"
    assert len(res.errors) == 2


def test_workflow_sets_suspected_when_sandbox_does_not_reproduce() -> None:
    """When sandbox fails without timeout, final verdict is SUSPECTED rather than VERIFIED."""
    class StubLLM:
        def generate_diagnosis(self, system_prompt: str, user_prompt: str) -> DiagnosisOutput:
            return _grounded_diagnosis()

    def failing_sandbox(cmd: list[str], timeout: int) -> tuple[int, str, str, bool]:
        return (1, "AssertionError: Expected mismatch", "", False)

    wf = LangGraphInvestigationWorkflow(
        retriever=_new_retriever(),
        llm_client=StubLLM(),
        sandbox_runner=failing_sandbox,
    )
    res = wf.run(project_id="lg-susp", zip_bytes=_archive_bug_zip())

    assert res.final_status == "SUSPECTED"
    assert res.finding.status == "SUSPECTED"
    assert res.verification is not None and res.verification.reproduced is False


def test_workflow_fastapi_endpoint_investigate_zip() -> None:
    """Exercise POST /workflow/investigate-zip end-to-end with trace and VERIFIED output."""
    class StubLLM:
        def generate_diagnosis(self, system_prompt: str, user_prompt: str) -> DiagnosisOutput:
            return _grounded_diagnosis()

    retriever = _new_retriever()
    app.dependency_overrides[get_hybrid_retriever] = lambda: retriever
    app.dependency_overrides[get_llm_dependency] = lambda: StubLLM()
    app.dependency_overrides[get_sandbox_runner_dependency] = lambda: (
        lambda cmd, timeout: (0, "1 passed", "", False)
    )
    try:
        client = TestClient(app)
        resp = client.post(
            "/workflow/investigate-zip",
            files={"file": ("chargesphere-bug.zip", _archive_bug_zip(), "application/zip")},
            data={"project_id": "lg-api", "max_retries": "2"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["final_status"] == "VERIFIED"
        assert [s["node"] for s in body["trace"]] == [
            "detect",
            "rewrite",
            "retrieve",
            "expand_graph",
            "rerank",
            "diagnose",
            "generate_test",
            "verify",
        ]
        assert body["diagnosis"]["validated_citations_count"] >= 5
        assert body["generated_test"]["junit_filename"] == "UnitMismatchRegressionTest.java"
    finally:
        app.dependency_overrides.clear()
