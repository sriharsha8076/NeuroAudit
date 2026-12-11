"""LangGraph investigation workflow:
detect -> rewrite -> retrieve -> expand_graph -> rerank -> diagnose -> generate_test -> verify.
"""

from __future__ import annotations

import tempfile
import time
from pathlib import Path
from typing import Any, Callable, TypedDict

from langgraph.graph import END, START, StateGraph

from agents.citation_validator import EvidenceBoundError, validate_diagnosis_citations
from agents.gemini_client import LLMClient
from agents.investigator import SYSTEM_PROMPT
from agents.models import TraceStep, ValidatedDiagnosis, WorkflowInvestigationResult
from agents.prompt_guard import format_delimited_evidence
from detection import run_deterministic_detection
from detection.models import CandidateFinding
from graph.models import GraphExpansionResult, ImpactAnalysisResponse
from ingestion.ingestor import IngestionInventory, ingest_zip_bytes
from project_intelligence import ProjectModel, extract_project_model
from retrieval.hybrid import HybridRetriever
from retrieval.models import (
    CompressedContextItem,
    RetrievalFilters,
    RetrievedChunk,
    RouteDecision,
)
from test_generation import (
    GeneratedRegressionTest,
    SandboxExecutionResult,
    execute_finding_in_zip_sandbox,
    generate_regression_test,
    run_test_in_sandbox,
)


class InvestigationGraphState(TypedDict):
    """Mutable workflow state carried across LangGraph nodes."""

    project_id: str
    inventory: IngestionInventory | None
    repo_dir: Path | None
    zip_bytes: bytes | None
    project_model: ProjectModel | None
    finding: CandidateFinding | None
    all_findings: list[CandidateFinding]
    finding_index: int

    rewritten_queries: list[str]
    broadened_retrieval: bool
    route: RouteDecision | None
    retrieved_chunks: list[RetrievedChunk]

    graph_expansion: GraphExpansionResult | None
    impact_analysis: ImpactAnalysisResponse | None

    reranked_chunks: list[RetrievedChunk]
    compressed_context: list[CompressedContextItem]
    compression_ratio: float | None

    diagnosis: ValidatedDiagnosis | None
    diagnosis_error: str | None
    retry_target: str | None
    diagnose_attempts: int
    retrieve_attempts: int
    verify_attempts: int
    max_retries: int

    generated_test: GeneratedRegressionTest | None
    verification: SandboxExecutionResult | None
    final_status: str

    trace: list[TraceStep]
    errors: list[str]


class LangGraphInvestigationWorkflow:
    """Stateful LangGraph agent orchestrating detection, RAG, graph expansion, LLM diagnosis, and verification."""

    def __init__(
        self,
        *,
        retriever: HybridRetriever,
        llm_client: LLMClient,
        max_retries: int = 2,
        sandbox_runner: Callable[[list[str], int], tuple[int, str, str, bool]] | None = None,
    ) -> None:
        self.retriever = retriever
        self.llm_client = llm_client
        self.max_retries = max(0, max_retries)
        self.sandbox_runner = sandbox_runner
        self._graph = self._compile_graph()

    @staticmethod
    def _append_trace(
        state: InvestigationGraphState,
        node: str,
        *,
        attempt: int,
        status: str,
        summary: str,
        started: float,
        metadata: dict[str, Any] | None = None,
    ) -> list[TraceStep]:
        step = TraceStep(
            step_number=len(state.get("trace", [])) + 1,
            node=node,
            attempt=attempt,
            status=status,  # type: ignore[arg-type]
            summary=summary,
            duration_ms=int((time.perf_counter() - started) * 1000),
            metadata=metadata or {},
        )
        return [*state.get("trace", []), step]

    def _node_detect(self, state: InvestigationGraphState) -> dict[str, Any]:
        started = time.perf_counter()
        pid = state["project_id"]
        inventory = state.get("inventory")
        model = state.get("project_model")
        finding = state.get("finding")
        all_findings = list(state.get("all_findings") or [])

        if inventory is None and state.get("zip_bytes") is not None:
            inventory = ingest_zip_bytes(
                state["zip_bytes"],  # type: ignore[arg-type]
                source_name=f"{pid}.zip",
                project_id=pid,
            )

        if model is None and inventory is not None:
            model = extract_project_model(inventory)

        if inventory is not None:
            self.retriever.index_project(pid, inventory, project_model=model)

        if finding is None and model is not None:
            detection = run_deterministic_detection(model)
            all_findings = detection.findings
            idx = state.get("finding_index", 0)
            if idx < len(all_findings):
                finding = all_findings[idx]

        if finding is None:
            trace = self._append_trace(
                state,
                "detect",
                attempt=1,
                status="failed",
                summary="No finding provided or detected cleanly.",
                started=started,
            )
            return {
                "inventory": inventory,
                "project_model": model,
                "all_findings": all_findings,
                "trace": trace,
                "errors": [*state.get("errors", []), "No semantic finding available to investigate."],
            }

        trace = self._append_trace(
            state,
            "detect",
            attempt=1,
            status="ok",
            summary=f"Selected finding {finding.id} ({finding.category}, {finding.severity}) on {finding.topic}.",
            started=started,
            metadata={"finding_id": finding.id, "category": finding.category, "total_findings": len(all_findings) or 1},
        )
        return {
            "inventory": inventory,
            "project_model": model,
            "finding": finding,
            "all_findings": all_findings or [finding],
            "final_status": finding.status,
            "trace": trace,
        }

    def _node_rewrite(self, state: InvestigationGraphState) -> dict[str, Any]:
        started = time.perf_counter()
        finding = state.get("finding")
        if finding is None:
            return {
                "trace": self._append_trace(
                    state, "rewrite", attempt=1, status="skipped", summary="Skipped rewrite (no finding).", started=started
                )
            }
        finding_queries = self.retriever.query_rewriter.rewrite_finding(finding)
        nl_rewrite = self.retriever.query_rewriter.rewrite_query(
            finding.summary,
            service=finding.services[0] if finding.services else None,
            event=finding.topic,
            field=finding.field,
        )
        combined = list(dict.fromkeys([*finding_queries, *nl_rewrite.rewritten_queries]))
        trace = self._append_trace(
            state,
            "rewrite",
            attempt=1,
            status="ok",
            summary=f"Generated {len(combined)} rewritten search queries.",
            started=started,
            metadata={"queries": combined},
        )
        return {"rewritten_queries": combined, "trace": trace}

    def _node_retrieve(self, state: InvestigationGraphState) -> dict[str, Any]:
        started = time.perf_counter()
        attempt = state.get("retrieve_attempts", 0) + 1
        pid = state["project_id"]
        finding = state.get("finding")
        queries = state.get("rewritten_queries") or []
        if finding is None or not queries:
            return {
                "retrieve_attempts": attempt,
                "trace": self._append_trace(
                    state, "retrieve", attempt=attempt, status="skipped", summary="No finding or queries.", started=started
                ),
            }

        broad = bool(state.get("broadened_retrieval", False))
        top_k = 8 if broad else 4
        by_id: dict[str, RetrievedChunk] = {}
        first_route: RouteDecision | None = None

        for q in queries:
            if not broad and finding.topic:
                scoped_hits, route, _, _ = self.retriever.search_routed(
                    pid,
                    q,
                    top_k=top_k,
                    filters=RetrievalFilters(event=finding.topic),
                    finding_category=finding.category,
                    expand_graph=False,
                )
                if first_route is None:
                    first_route = route
                for hit in scoped_hits:
                    cur = by_id.get(hit.chunk.chunk_id)
                    if cur is None or hit.score > cur.score:
                        by_id[hit.chunk.chunk_id] = hit

            broad_hits, route, _, _ = self.retriever.search_routed(
                pid,
                q,
                top_k=top_k,
                finding_category=finding.category,
                expand_graph=False,
            )
            if first_route is None:
                first_route = route
            for hit in broad_hits:
                cur = by_id.get(hit.chunk.chunk_id)
                if cur is None or hit.score > cur.score:
                    by_id[hit.chunk.chunk_id] = hit

        merged = sorted(by_id.values(), key=lambda h: (-h.score, h.chunk.chunk_id))
        trace = self._append_trace(
            state,
            "retrieve",
            attempt=attempt,
            status="ok",
            summary=f"Retrieved {len(merged)} candidate chunks (broadened={broad}).",
            started=started,
            metadata={"chunks_count": len(merged), "broadened": broad},
        )
        return {
            "retrieve_attempts": attempt,
            "route": first_route,
            "retrieved_chunks": merged[:14],
            "trace": trace,
        }

    def _node_expand_graph(self, state: InvestigationGraphState) -> dict[str, Any]:
        started = time.perf_counter()
        pid = state["project_id"]
        finding = state.get("finding")
        if finding is None:
            return {
                "trace": self._append_trace(
                    state, "expand_graph", attempt=1, status="skipped", summary="No finding.", started=started
                )
            }

        target = finding.field or finding.topic or (finding.services[0] if finding.services else "")
        impact = self.retriever.graph_store.analyze_impact(pid, target)
        seed_q = f"{finding.topic} {finding.field} {' '.join(finding.services)}"
        expansion = self.retriever.graph_store.expand_for_query(
            pid,
            seed_q,
            seed_service=finding.services[0] if finding.services else None,
            seed_event=finding.topic,
            seed_field=finding.field,
        )

        # Pull additional cross-service chunks discovered via graph expansion.
        existing = {h.chunk.chunk_id: h for h in state.get("retrieved_chunks", [])}
        if expansion.expansion_terms:
            g_hits, _ = self.retriever.search_with_graph(
                pid,
                " ".join([seed_q, *expansion.expansion_terms[:8]]),
                top_k=10,
            )
            for hit in g_hits:
                cur = existing.get(hit.chunk.chunk_id)
                if cur is None or hit.score > cur.score:
                    existing[hit.chunk.chunk_id] = hit

        # Pull targeted service implementation/rule chunks for every Neo4j-connected service.
        for svc in expansion.matched_services[:4]:
            svc_hits = self.retriever.search(
                pid,
                f"{svc} service handler {finding.topic} {finding.field} {finding.consumer_unit}",
                top_k=3,
                filters=RetrievalFilters(service=svc),
            )
            for hit in svc_hits:
                cur = existing.get(hit.chunk.chunk_id)
                if cur is None or hit.score > cur.score:
                    existing[hit.chunk.chunk_id] = hit

        merged = sorted(existing.values(), key=lambda h: (-h.score, h.chunk.chunk_id))
        trace = self._append_trace(
            state,
            "expand_graph",
            attempt=1,
            status="ok",
            summary=(
                f"Expanded graph across {len(impact.affected_services)} services, "
                f"{len(impact.affected_events)} events, {len(impact.affected_tables)} tables."
            ),
            started=started,
            metadata={
                "affected_services": impact.affected_services,
                "affected_tables": impact.affected_tables,
                "expansion_terms": expansion.expansion_terms,
            },
        )
        return {
            "graph_expansion": expansion,
            "impact_analysis": impact,
            "retrieved_chunks": merged[:24],
            "trace": trace,
        }

    def _node_rerank(self, state: InvestigationGraphState) -> dict[str, Any]:
        started = time.perf_counter()
        finding = state.get("finding")
        candidates = state.get("retrieved_chunks") or []
        if finding is None or not candidates:
            return {
                "reranked_chunks": [],
                "compressed_context": [],
                "trace": self._append_trace(
                    state, "rerank", attempt=1, status="skipped", summary="No candidates to rerank.", started=started
                ),
            }

        rerank_query = (
            f"{finding.title} {finding.field} {finding.producer_unit} {finding.consumer_unit} {' '.join(finding.services)}"
        )
        reranked = self.retriever.reranker.rerank(rerank_query, candidates, top_k=10)
        compressed, ratio = self.retriever.compressor.compress(
            reranked,
            rerank_query,
            extra_terms=state.get("rewritten_queries") or (),
        )
        trace = self._append_trace(
            state,
            "rerank",
            attempt=1,
            status="ok",
            summary=f"Reranked {len(candidates)} -> {len(reranked)} chunks; compressed ratio={ratio:.2f}.",
            started=started,
            metadata={
                "reranked_ids": [r.chunk.chunk_id for r in reranked],
                "compression_ratio": ratio,
            },
        )
        return {
            "reranked_chunks": reranked,
            "compressed_context": compressed,
            "compression_ratio": ratio,
            "trace": trace,
        }

    def _node_diagnose(self, state: InvestigationGraphState) -> dict[str, Any]:
        started = time.perf_counter()
        attempt = state.get("diagnose_attempts", 0) + 1
        finding = state.get("finding")
        reranked = state.get("reranked_chunks") or state.get("retrieved_chunks") or []
        pid = state["project_id"]

        if finding is None:
            return {
                "diagnose_attempts": attempt,
                "retry_target": "end",
                "trace": self._append_trace(
                    state, "diagnose", attempt=attempt, status="failed", summary="Missing finding.", started=started
                ),
            }

        evidence_prompt, injection_count = format_delimited_evidence(finding, reranked)
        impact = state.get("impact_analysis")
        graph_note = ""
        if impact is not None and impact.affected_services:
            graph_note = (
                "\nGRAPH_IMPACT_SUMMARY:\n"
                f"- affected_services: {', '.join(impact.affected_services)}\n"
                f"- affected_events: {', '.join(impact.affected_events)}\n"
                f"- affected_tables: {', '.join(impact.affected_tables)}\n"
            )
        prev_error = state.get("diagnosis_error")
        retry_note = f"\nPREVIOUS_VALIDATION_ERROR: {prev_error}\n" if prev_error else ""
        user_prompt = (
            "Produce a grounded JSON diagnosis for the finding below using ONLY the provided evidence.\n"
            f"{graph_note}{retry_note}\n{evidence_prompt}"
        )

        try:
            raw_diag = self.llm_client.generate_diagnosis(SYSTEM_PROMPT, user_prompt)
            validated_diag, cit_count, rejected_claims = validate_diagnosis_citations(
                raw_diag,
                finding,
                reranked,
            )
        except EvidenceBoundError as exc:
            err_msg = f"Citation validation error on attempt {attempt}: {exc}"
            can_retry = attempt <= state.get("max_retries", self.max_retries)
            target = (
                "retry_retrieve"
                if (can_retry and not state.get("broadened_retrieval", False))
                else ("retry_diagnose" if can_retry else "end")
            )
            trace = self._append_trace(
                state,
                "diagnose",
                attempt=attempt,
                status="retry" if can_retry else "failed",
                summary=err_msg,
                started=started,
                metadata={"retry_target": target},
            )
            return {
                "diagnose_attempts": attempt,
                "diagnosis_error": err_msg,
                "retry_target": target,
                "broadened_retrieval": True if target == "retry_retrieve" else state.get("broadened_retrieval", False),
                "errors": [*state.get("errors", []), err_msg],
                "trace": trace,
            }
        except Exception as exc:
            err_msg = f"LLM invocation error on attempt {attempt}: {exc}"
            can_retry = attempt <= state.get("max_retries", self.max_retries)
            target = "retry_diagnose" if can_retry else "end"
            trace = self._append_trace(
                state,
                "diagnose",
                attempt=attempt,
                status="retry" if can_retry else "failed",
                summary=err_msg,
                started=started,
                metadata={"retry_target": target},
            )
            return {
                "diagnose_attempts": attempt,
                "diagnosis_error": err_msg,
                "retry_target": target,
                "errors": [*state.get("errors", []), err_msg],
                "trace": trace,
            }

        validated = ValidatedDiagnosis(
            finding_id=finding.id,
            project_id=pid,
            status=finding.status,
            rewritten_queries=state.get("rewritten_queries") or [],
            diagnosis=validated_diag,
            validated_citations_count=cit_count,
            rejected_claims=rejected_claims,
            injection_attempts_detected=injection_count,
            retrieved_chunk_ids=[h.chunk.chunk_id for h in reranked],
        )
        trace = self._append_trace(
            state,
            "diagnose",
            attempt=attempt,
            status="ok",
            summary=f"Produced schema-valid diagnosis with {cit_count} grounded citations.",
            started=started,
            metadata={"citations": cit_count, "rejected_claims": len(rejected_claims), "injections_blocked": injection_count},
        )
        return {
            "diagnose_attempts": attempt,
            "diagnosis": validated,
            "diagnosis_error": None,
            "retry_target": "generate_test",
            "trace": trace,
        }

    def _node_generate_test(self, state: InvestigationGraphState) -> dict[str, Any]:
        started = time.perf_counter()
        finding = state.get("finding")
        if finding is None:
            return {
                "trace": self._append_trace(
                    state, "generate_test", attempt=1, status="skipped", summary="No finding.", started=started
                )
            }
        generated = generate_regression_test(finding, project_model=state.get("project_model"))
        trace = self._append_trace(
            state,
            "generate_test",
            attempt=1,
            status="ok",
            summary=f"Generated {generated.junit_filename} and {generated.contract_test_filename}.",
            started=started,
            metadata={"test_id": generated.test_id},
        )
        return {"generated_test": generated, "trace": trace}

    def _node_verify(self, state: InvestigationGraphState) -> dict[str, Any]:
        started = time.perf_counter()
        attempt = state.get("verify_attempts", 0) + 1
        finding = state.get("finding")
        gen_test = state.get("generated_test")
        if finding is None or gen_test is None:
            return {
                "verify_attempts": attempt,
                "retry_target": "end",
                "trace": self._append_trace(
                    state, "verify", attempt=attempt, status="skipped", summary="Skipped sandbox execution.", started=started
                ),
            }

        repo_dir = state.get("repo_dir")
        zip_bytes = state.get("zip_bytes")
        result: SandboxExecutionResult | None = None

        if zip_bytes is not None:
            _t, result = execute_finding_in_zip_sandbox(
                zip_bytes,
                finding,
                runner_fn=self.sandbox_runner,
            )
        elif repo_dir is not None and repo_dir.is_dir():
            result = run_test_in_sandbox(
                repo_dir,
                gen_test,
                runner_fn=self.sandbox_runner,
            )
        else:
            # No executable repo snapshot provided; record non-reproduced SUSPECTED safely.
            result = SandboxExecutionResult(
                test_id=gen_test.test_id,
                finding_id=finding.id,
                project_id=state["project_id"],
                reproduced=False,
                resulting_status="SUSPECTED",
                exit_code=-1,
                timed_out=False,
                sandbox_image="none",
                stderr="No repository directory or ZIP snapshot provided for sandbox execution.",
            )

        if result.timed_out and attempt <= state.get("max_retries", self.max_retries):
            err_msg = f"Sandbox verification timed out on attempt {attempt}; retrying."
            trace = self._append_trace(
                state,
                "verify",
                attempt=attempt,
                status="retry",
                summary=err_msg,
                started=started,
            )
            return {
                "verify_attempts": attempt,
                "verification": result,
                "retry_target": "retry_verify",
                "errors": [*state.get("errors", []), err_msg],
                "trace": trace,
            }

        updated_finding = finding.model_copy(update={"status": result.resulting_status})
        updated_diag = state.get("diagnosis")
        if updated_diag is not None:
            updated_diag = updated_diag.model_copy(update={"status": result.resulting_status})

        trace = self._append_trace(
            state,
            "verify",
            attempt=attempt,
            status="ok",
            summary=f"Sandbox verdict: {result.resulting_status} (reproduced={result.reproduced}, exit={result.exit_code}).",
            started=started,
            metadata={"resulting_status": result.resulting_status, "exit_code": result.exit_code},
        )
        return {
            "verify_attempts": attempt,
            "verification": result,
            "finding": updated_finding,
            "diagnosis": updated_diag,
            "final_status": result.resulting_status,
            "retry_target": "end",
            "trace": trace,
        }

    @staticmethod
    def _route_after_diagnose(state: InvestigationGraphState) -> str:
        target = state.get("retry_target")
        if target in {"generate_test", "retry_retrieve", "retry_diagnose"}:
            return target
        return "end"

    @staticmethod
    def _route_after_verify(state: InvestigationGraphState) -> str:
        if state.get("retry_target") == "retry_verify":
            return "retry_verify"
        return "end"

    def _compile_graph(self):
        graph = StateGraph(InvestigationGraphState)
        graph.add_node("detect", self._node_detect)
        graph.add_node("rewrite", self._node_rewrite)
        graph.add_node("retrieve", self._node_retrieve)
        graph.add_node("expand_graph", self._node_expand_graph)
        graph.add_node("rerank", self._node_rerank)
        graph.add_node("diagnose", self._node_diagnose)
        graph.add_node("generate_test", self._node_generate_test)
        graph.add_node("verify", self._node_verify)

        graph.add_edge(START, "detect")
        graph.add_edge("detect", "rewrite")
        graph.add_edge("rewrite", "retrieve")
        graph.add_edge("retrieve", "expand_graph")
        graph.add_edge("expand_graph", "rerank")
        graph.add_edge("rerank", "diagnose")
        graph.add_conditional_edges(
            "diagnose",
            self._route_after_diagnose,
            {
                "generate_test": "generate_test",
                "retry_retrieve": "retrieve",
                "retry_diagnose": "diagnose",
                "end": END,
            },
        )
        graph.add_edge("generate_test", "verify")
        graph.add_conditional_edges(
            "verify",
            self._route_after_verify,
            {
                "retry_verify": "verify",
                "end": END,
            },
        )
        return graph.compile()

    def run(
        self,
        *,
        project_id: str,
        finding: CandidateFinding | None = None,
        inventory: IngestionInventory | None = None,
        project_model: ProjectModel | None = None,
        repo_dir: Path | None = None,
        zip_bytes: bytes | None = None,
        finding_index: int = 0,
    ) -> WorkflowInvestigationResult:
        """Execute the full LangGraph workflow end-to-end and return state + execution trace."""
        initial_state: InvestigationGraphState = {
            "project_id": project_id,
            "inventory": inventory,
            "repo_dir": repo_dir,
            "zip_bytes": zip_bytes,
            "project_model": project_model,
            "finding": finding,
            "all_findings": [],
            "finding_index": finding_index,
            "rewritten_queries": [],
            "broadened_retrieval": False,
            "route": None,
            "retrieved_chunks": [],
            "graph_expansion": None,
            "impact_analysis": None,
            "reranked_chunks": [],
            "compressed_context": [],
            "compression_ratio": None,
            "diagnosis": None,
            "diagnosis_error": None,
            "retry_target": None,
            "diagnose_attempts": 0,
            "retrieve_attempts": 0,
            "verify_attempts": 0,
            "max_retries": self.max_retries,
            "generated_test": None,
            "verification": None,
            "final_status": finding.status if finding else "CANDIDATE",
            "trace": [],
            "errors": [],
        }

        final_state = self._graph.invoke(initial_state)
        final_finding = final_state.get("finding")
        if final_finding is None:
            raise ValueError("; ".join(final_state.get("errors") or ["Workflow produced no finding"]))

        retries_used = sum(1 for step in final_state.get("trace", []) if step.status == "retry")
        return WorkflowInvestigationResult(
            project_id=project_id,
            finding=final_finding,
            final_status=final_state.get("final_status", final_finding.status),  # type: ignore[arg-type]
            rewritten_queries=final_state.get("rewritten_queries", []),
            route=final_state.get("route"),
            graph_expansion=final_state.get("graph_expansion"),
            impact_analysis=final_state.get("impact_analysis"),
            reranked_chunk_ids=[h.chunk.chunk_id for h in final_state.get("reranked_chunks", [])],
            retrieved_file_paths=list(
                dict.fromkeys(
                    h.chunk.file_path
                    for h in (
                        final_state.get("retrieved_chunks")
                        or final_state.get("reranked_chunks")
                        or []
                    )
                )
            ),
            compressed_context=final_state.get("compressed_context", []),
            diagnosis=final_state.get("diagnosis"),
            generated_test=final_state.get("generated_test"),
            verification=final_state.get("verification"),
            retries_used=retries_used,
            trace=final_state.get("trace", []),
            errors=final_state.get("errors", []),
        )
