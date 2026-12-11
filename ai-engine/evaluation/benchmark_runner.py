"""Executable NeuroAudit benchmark runner across all four evaluation configurations (A-D)."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Sequence

from agents.langgraph_agent import LangGraphInvestigationWorkflow
from agents.models import WorkflowInvestigationResult
from config import Settings
from detection.models import CandidateFinding, DetectionResult
from detection.runner import run_deterministic_detection
from embeddings.bge_m3 import LocalSemanticEmbedder
from evaluation.benchmark_agents import (
    EvidenceGroundingLLM,
    GeminiRagStreamClassifier,
    LlmMode,
    OfflineRagChunkClassifier,
    SandboxMode,
    build_multi_aspect_stream_queries,
    check_docker_sandbox_available,
    resolve_llm_mode,
)
from evaluation.loader import (
    default_benchmark_dir,
    load_benchmark_dataset,
    validate_case_events_against_schemas,
)
from evaluation.models import (
    BenchmarkDataset,
    BenchmarkExecutionReport,
    ConfigCaseOutcome,
    ConfigEvaluationSummary,
    LoadedBenchmarkCase,
)
from ingestion.ingestor import IngestionInventory, ingest_zip_bytes
from project_intelligence import ProjectModel, extract_project_model
from retrieval.hybrid import HybridRetriever
from retrieval.models import RetrievedChunk

ALL_CONFIGS: tuple[str, ...] = (
    "json_schema_only",
    "deterministic_rules",
    "hybrid_rag_llm",
    "graph_rag_rules_verify",
)
DEFAULT_CONFIGS: tuple[str, ...] = ALL_CONFIGS


@dataclass
class _RepoCacheEntry:
    zip_bytes: bytes
    inventory: IngestionInventory
    model: ProjectModel
    detection: DetectionResult
    detection_ms: float


@dataclass
class _BenchmarkRunContext:
    repo_root: Path
    llm_mode: str
    sandbox_mode: str
    settings: Settings
    repo_cache: dict[str, _RepoCacheEntry]
    workflow_cache: dict[tuple[str, str], tuple[WorkflowInvestigationResult, float]]
    pure_rag_retrievers: dict[str, tuple[HybridRetriever, str, float]]
    full_rag_retrievers: dict[str, tuple[HybridRetriever, str]]


def default_repo_root() -> Path:
    """Resolve the repository root containing .git and demo/chargesphere."""
    return Path(__file__).resolve().parents[2]


def export_repo_ref_zip(repo_root: Path, repo_ref: str, subpath: str = "demo/chargesphere") -> bytes:
    """Export a git ref's microservice directory to an in-memory ZIP archive."""
    spec = f"{repo_ref}:{subpath}" if subpath else repo_ref
    completed = subprocess.run(
        ["git", "archive", "--format=zip", spec],
        cwd=str(repo_root),
        capture_output=True,
        check=False,
    )
    if completed.returncode != 0:
        stderr = completed.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"git archive failed for '{spec}': {stderr}")
    return completed.stdout


def _get_repo_artifacts(ctx: _BenchmarkRunContext, repo_ref: str) -> _RepoCacheEntry:
    if repo_ref in ctx.repo_cache:
        return ctx.repo_cache[repo_ref]
    start = time.perf_counter()
    zip_bytes = export_repo_ref_zip(ctx.repo_root, repo_ref, subpath="demo/chargesphere")
    pid = f"bench-{repo_ref.replace('/', '_')}"
    inventory = ingest_zip_bytes(
        zip_bytes,
        source_name=f"chargesphere-{repo_ref.replace('/', '_')}.zip",
        project_id=pid,
    )
    model = extract_project_model(inventory)
    detection = run_deterministic_detection(model)
    elapsed_ms = (time.perf_counter() - start) * 1000.0
    entry = _RepoCacheEntry(
        zip_bytes=zip_bytes,
        inventory=inventory,
        model=model,
        detection=detection,
        detection_ms=elapsed_ms,
    )
    ctx.repo_cache[repo_ref] = entry
    return entry


def _basename(path_str: str) -> str:
    return Path(path_str.replace("\\", "/")).name


def _select_stream_finding(
    findings: list[CandidateFinding],
    item: LoadedBenchmarkCase,
) -> CandidateFinding:
    """Pick the finding matching incoming stream topics (stream-driven, not ground truth)."""
    stream_topics = {ev.topic for ev in item.case.events}
    matching = [f for f in findings if f.topic in stream_topics]
    if matching:
        # Prefer last corrupted/final event topic if multiple exist (e.g. refund flow).
        for ev in reversed(item.case.events):
            for f in matching:
                if f.topic == ev.topic:
                    return f
        return matching[0]
    return findings[0]


def _make_retriever(ctx: _BenchmarkRunContext) -> HybridRetriever:
    return HybridRetriever(embedder=LocalSemanticEmbedder(), settings=ctx.settings)


def _mock_sandbox_runner(cmd: list[str], _timeout: int) -> tuple[int, str, str, bool]:
    """Safe unit-test mock runner checking Docker isolation flags without executing on host."""
    has_none = "--network=none" in cmd
    has_ro = any(a.endswith(":/workspace/repo:ro") for a in cmd)
    if not (has_none and has_ro):
        return 1, "", "Missing isolation flags", False
    return 0, 'NEUROAUDIT_SANDBOX_RESULT={"reproduced": true, "mode": "mock"}', "", False


def _evaluate_json_schema_only(
    item: LoadedBenchmarkCase,
    dataset: BenchmarkDataset,
    ctx: _BenchmarkRunContext,
) -> ConfigCaseOutcome:
    """Config A: Draft 2020-12 JSON Schema payload validation baseline."""
    start = time.perf_counter()
    schema_errors = validate_case_events_against_schemas(item.case, dataset.schemas)
    elapsed_ms = (time.perf_counter() - start) * 1000.0

    schema_valid = len(schema_errors) == 0
    predicted_positive = not schema_valid
    predicted_categories = ["SCHEMA_VIOLATION"] if predicted_positive else []
    expected_cat = item.ground_truth.expected_category
    matched = (not predicted_positive) if not item.case.is_corrupted else False

    return ConfigCaseOutcome(
        config_name="json_schema_only",
        case_id=item.case.case_id,
        repo_ref=item.case.repo_ref,
        is_corrupted=item.case.is_corrupted,
        expected_category=expected_cat,
        predicted_positive=predicted_positive,
        predicted_categories=predicted_categories,
        matched_expected_category=matched,
        evidence_files_found=[],
        evidence_hit=False,
        schema_valid=schema_valid,
        reproduced=False,
        final_status="SCHEMA_OK" if schema_valid else "SCHEMA_ERROR",
        diagnosis_grounded=None,
        llm_mode=None,
        sandbox_mode=None,
        latency_ms=round(elapsed_ms, 3),
        notes=(
            "; ".join(schema_errors)
            if schema_errors
            else "All payloads valid against JSON Schema; semantic boundary bugs undetected"
        ),
    )


def _evaluate_deterministic_rules(
    item: LoadedBenchmarkCase,
    dataset: BenchmarkDataset,
    ctx: _BenchmarkRunContext,
) -> ConfigCaseOutcome:
    """Config B: deterministic semantic detectors over ProjectModel without RAG or sandbox."""
    repo = _get_repo_artifacts(ctx, item.case.repo_ref)
    detection = repo.detection
    schema_valid = len(validate_case_events_against_schemas(item.case, dataset.schemas)) == 0
    predicted_categories = sorted({f.category for f in detection.findings})
    predicted_positive = len(detection.findings) > 0
    expected_cat = item.ground_truth.expected_category

    if item.case.is_corrupted:
        matched = expected_cat in predicted_categories if expected_cat else False
        matching_findings = [f for f in detection.findings if f.category == expected_cat]
        found_basenames = sorted(
            {_basename(ev.file_path) for f in matching_findings for ev in f.evidence}
        )
        expected_files = item.ground_truth.expected_evidence_files
        evidence_hit = bool(expected_files) and all(req in found_basenames for req in expected_files)
        status = "CANDIDATE" if matched else "NONE"
    else:
        matched = not predicted_positive
        found_basenames = sorted(
            {_basename(ev.file_path) for f in detection.findings for ev in f.evidence}
        )
        evidence_hit = not predicted_positive
        status = "CLEAN" if not predicted_positive else "CANDIDATE"

    return ConfigCaseOutcome(
        config_name="deterministic_rules",
        case_id=item.case.case_id,
        repo_ref=item.case.repo_ref,
        is_corrupted=item.case.is_corrupted,
        expected_category=expected_cat,
        predicted_positive=predicted_positive,
        predicted_categories=predicted_categories,
        matched_expected_category=matched,
        evidence_files_found=found_basenames,
        evidence_hit=evidence_hit,
        schema_valid=schema_valid,
        reproduced=False,
        final_status=status,
        diagnosis_grounded=None,
        latency_ms=round(repo.detection_ms, 3),
        notes=f"findings={len(detection.findings)} checked_links={detection.checked_links}",
    )


def _evaluate_hybrid_rag_llm(
    item: LoadedBenchmarkCase,
    dataset: BenchmarkDataset,
    ctx: _BenchmarkRunContext,
) -> ConfigCaseOutcome:
    """Config C: Hybrid RAG (dense + BM25, no graph expansion/rules/sandbox) + LLM classification."""
    repo = _get_repo_artifacts(ctx, item.case.repo_ref)
    repo_ref = item.case.repo_ref

    if repo_ref in ctx.pure_rag_retrievers:
        retriever, pid, index_ms = ctx.pure_rag_retrievers[repo_ref]
    else:
        idx_start = time.perf_counter()
        retriever = _make_retriever(ctx)
        pid = f"configc-{repo_ref.replace('/', '_')}"
        # Pass project_model=None so pure Hybrid RAG excludes knowledge graph / lineage rules.
        retriever.index_project(pid, repo.inventory, project_model=None)
        index_ms = (time.perf_counter() - idx_start) * 1000.0
        ctx.pure_rag_retrievers[repo_ref] = (retriever, pid, index_ms)

    query_start = time.perf_counter()
    by_chunk_id: dict[str, RetrievedChunk] = {}
    for q in build_multi_aspect_stream_queries(item.case):
        for hit in retriever.search(pid, q, top_k=4):
            cur = by_chunk_id.get(hit.chunk.chunk_id)
            if cur is None or hit.score > cur.score:
                by_chunk_id[hit.chunk.chunk_id] = hit
    hits: list[RetrievedChunk] = sorted(
        by_chunk_id.values(), key=lambda h: (-h.score, h.chunk.chunk_id)
    )[:10]

    if ctx.llm_mode == "gemini":
        classifier: OfflineRagChunkClassifier | GeminiRagStreamClassifier = GeminiRagStreamClassifier(
            settings=ctx.settings
        )
    else:
        classifier = OfflineRagChunkClassifier()

    predicted_categories, citations, notes = classifier.classify(item.case, hits)
    query_ms = (time.perf_counter() - query_start) * 1000.0

    predicted_positive = len(predicted_categories) > 0
    expected_cat = item.ground_truth.expected_category
    retrieved_files = sorted({_basename(h.chunk.file_path) for h in hits})
    found_basenames = sorted({_basename(c.file_path) for c in citations}) or retrieved_files

    if item.case.is_corrupted:
        matched = expected_cat in predicted_categories if expected_cat else False
        expected_files = item.ground_truth.expected_evidence_files
        evidence_hit = matched and bool(expected_files) and all(
            req in found_basenames for req in expected_files
        )
        status = "SUSPECTED" if matched else "MISSED"
    else:
        matched = not predicted_positive
        evidence_hit = not predicted_positive
        status = "CLEAN" if not predicted_positive else "FALSE_POSITIVE"

    return ConfigCaseOutcome(
        config_name="hybrid_rag_llm",
        case_id=item.case.case_id,
        repo_ref=repo_ref,
        is_corrupted=item.case.is_corrupted,
        expected_category=expected_cat,
        predicted_positive=predicted_positive,
        predicted_categories=predicted_categories,
        matched_expected_category=matched,
        evidence_files_found=found_basenames,
        evidence_hit=evidence_hit,
        schema_valid=len(validate_case_events_against_schemas(item.case, dataset.schemas)) == 0,
        reproduced=False,
        final_status=status,
        retrieved_files=retrieved_files,
        retrieved_contexts=[h.chunk.text[:400] for h in hits],
        validated_citations_count=len(citations),
        rejected_claims_count=0,
        diagnosis_grounded=bool(citations) if predicted_positive else None,
        trace_nodes=["retrieve", "diagnose"],
        llm_mode=ctx.llm_mode,
        sandbox_mode="none",
        latency_ms=round(index_ms + query_ms, 3),
        notes=notes,
    )


def _evaluate_graph_rag_rules_verify(
    item: LoadedBenchmarkCase,
    dataset: BenchmarkDataset,
    ctx: _BenchmarkRunContext,
) -> ConfigCaseOutcome:
    """Config D: Full LangGraph pipeline (Graph-RAG + rules + rerank + diagnosis + sandbox test)."""
    repo = _get_repo_artifacts(ctx, item.case.repo_ref)
    repo_ref = item.case.repo_ref
    schema_valid = len(validate_case_events_against_schemas(item.case, dataset.schemas)) == 0

    if repo_ref in ctx.full_rag_retrievers:
        retriever, pid = ctx.full_rag_retrievers[repo_ref]
    else:
        retriever = _make_retriever(ctx)
        pid = f"configd-{repo_ref.replace('/', '_')}"
        retriever.index_project(pid, repo.inventory, project_model=repo.model)
        ctx.full_rag_retrievers[repo_ref] = (retriever, pid)

    findings = repo.detection.findings
    if not findings:
        start = time.perf_counter()
        by_id: dict[str, RetrievedChunk] = {}
        for q in build_multi_aspect_stream_queries(item.case):
            routed_hits, _, _, _ = retriever.search_routed(
                pid, q, top_k=4, expand_graph=True
            )
            for hit in routed_hits:
                cur = by_id.get(hit.chunk.chunk_id)
                if cur is None or hit.score > cur.score:
                    by_id[hit.chunk.chunk_id] = hit
        merged_hits = sorted(by_id.values(), key=lambda h: (-h.score, h.chunk.chunk_id))[:10]
        elapsed_ms = repo.detection_ms + (time.perf_counter() - start) * 1000.0
        retrieved_files = sorted({_basename(h.chunk.file_path) for h in merged_hits})
        return ConfigCaseOutcome(
            config_name="graph_rag_rules_verify",
            case_id=item.case.case_id,
            repo_ref=repo_ref,
            is_corrupted=item.case.is_corrupted,
            expected_category=item.ground_truth.expected_category,
            predicted_positive=False,
            predicted_categories=[],
            matched_expected_category=not item.case.is_corrupted,
            evidence_files_found=[],
            evidence_hit=not item.case.is_corrupted,
            schema_valid=schema_valid,
            reproduced=False,
            final_status="CLEAN",
            retrieved_files=retrieved_files,
            retrieved_contexts=[h.chunk.text[:400] for h in merged_hits],
            validated_citations_count=0,
            rejected_claims_count=0,
            diagnosis_grounded=None,
            trace_nodes=["detect", "rewrite", "retrieve", "expand_graph"],
            llm_mode=ctx.llm_mode,
            sandbox_mode=ctx.sandbox_mode,
            latency_ms=round(elapsed_ms, 3),
            notes="No semantic violations detected across ProjectModel links.",
        )

    selected = _select_stream_finding(findings, item)
    cache_key = (repo_ref, selected.id)
    if cache_key in ctx.workflow_cache:
        wf_result, wf_ms = ctx.workflow_cache[cache_key]
    else:
        wf_start = time.perf_counter()
        if ctx.llm_mode == "gemini":
            from agents.gemini_client import GeminiLLMClient

            llm_client = GeminiLLMClient(settings=ctx.settings)
        else:
            llm_client = EvidenceGroundingLLM()

        sandbox_fn = _mock_sandbox_runner if ctx.sandbox_mode == "mock" else None
        workflow = LangGraphInvestigationWorkflow(
            retriever=retriever,
            llm_client=llm_client,
            max_retries=2,
            sandbox_runner=sandbox_fn,
        )
        wf_result = workflow.run(
            project_id=pid,
            finding=selected,
            inventory=repo.inventory,
            project_model=repo.model,
            zip_bytes=repo.zip_bytes,
        )
        wf_ms = repo.detection_ms + (time.perf_counter() - wf_start) * 1000.0
        ctx.workflow_cache[cache_key] = (wf_result, wf_ms)

    predicted_categories = sorted({f.category for f in findings})
    expected_cat = item.ground_truth.expected_category
    reproduced = bool(wf_result.verification and wf_result.verification.reproduced)
    retrieved_files = sorted(
        {_basename(fp) for fp in wf_result.retrieved_file_paths}
        | {_basename(item_ctx.file_path) for item_ctx in wf_result.compressed_context}
    )
    cit_count = wf_result.diagnosis.validated_citations_count if wf_result.diagnosis else 0
    rej_count = len(wf_result.diagnosis.rejected_claims) if wf_result.diagnosis else 0

    found_basenames = sorted({_basename(ev.file_path) for ev in selected.evidence})
    if item.case.is_corrupted:
        matched = expected_cat in predicted_categories if expected_cat else False
        expected_files = item.ground_truth.expected_evidence_files
        evidence_hit = matched and bool(expected_files) and all(
            req in found_basenames for req in expected_files
        )
    else:
        matched = False
        evidence_hit = False

    return ConfigCaseOutcome(
        config_name="graph_rag_rules_verify",
        case_id=item.case.case_id,
        repo_ref=repo_ref,
        is_corrupted=item.case.is_corrupted,
        expected_category=expected_cat,
        predicted_positive=True,
        predicted_categories=predicted_categories,
        matched_expected_category=matched,
        evidence_files_found=found_basenames,
        evidence_hit=evidence_hit,
        schema_valid=schema_valid,
        reproduced=reproduced,
        final_status=wf_result.final_status,
        retrieved_files=retrieved_files,
        retrieved_contexts=[c.compressed_text[:400] for c in wf_result.compressed_context],
        validated_citations_count=cit_count,
        rejected_claims_count=rej_count,
        diagnosis_grounded=bool(wf_result.diagnosis is not None and cit_count >= 5),
        trace_nodes=[step.node for step in wf_result.trace],
        llm_mode=ctx.llm_mode,
        sandbox_mode=ctx.sandbox_mode,
        latency_ms=round(wf_ms, 3),
        notes=(
            f"status={wf_result.final_status} citations={cit_count} "
            f"reproduced={reproduced} retries={wf_result.retries_used}"
        ),
    )


ConfigEvaluator = Callable[
    [LoadedBenchmarkCase, BenchmarkDataset, _BenchmarkRunContext],
    ConfigCaseOutcome,
]

CONFIG_REGISTRY: dict[str, ConfigEvaluator] = {
    "json_schema_only": _evaluate_json_schema_only,
    "deterministic_rules": _evaluate_deterministic_rules,
    "hybrid_rag_llm": _evaluate_hybrid_rag_llm,
    "graph_rag_rules_verify": _evaluate_graph_rag_rules_verify,
}


def summarize_config_outcomes(
    config_name: str,
    outcomes: list[ConfigCaseOutcome],
    ground_truth_by_id: dict[str, list[str]] | None = None,
) -> ConfigEvaluationSummary:
    """Aggregate confusion matrix, rates, evidence accuracy, reproduction, and retrieval recall."""
    corrupted = [o for o in outcomes if o.is_corrupted]
    valid = [o for o in outcomes if not o.is_corrupted]

    tp = sum(1 for o in corrupted if o.matched_expected_category)
    fn = len(corrupted) - tp
    fp = sum(1 for o in valid if o.predicted_positive)
    tn = len(valid) - fp

    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    fpr = fp / (fp + tn) if (fp + tn) > 0 else 0.0
    evidence_accuracy = (
        sum(1 for o in corrupted if o.evidence_hit) / len(corrupted)
        if corrupted
        else 0.0
    )
    reproduction_rate = (
        sum(1 for o in corrupted if o.reproduced is True) / len(corrupted)
        if corrupted
        else 0.0
    )
    grounding_rate = (
        sum(1 for o in corrupted if o.diagnosis_grounded is True) / len(corrupted)
        if corrupted
        else 0.0
    )

    retrieval_scores: list[float] = []
    if ground_truth_by_id:
        for o in outcomes:
            rel_files = set(ground_truth_by_id.get(o.case_id, []))
            if rel_files and o.retrieved_files:
                retrieval_scores.append(len(rel_files & set(o.retrieved_files)) / len(rel_files))
            elif rel_files and config_name in ("hybrid_rag_llm", "graph_rag_rules_verify"):
                retrieval_scores.append(0.0)
    retrieval_recall = (
        sum(retrieval_scores) / len(retrieval_scores) if retrieval_scores else 0.0
    )

    avg_latency = sum(o.latency_ms for o in outcomes) / len(outcomes) if outcomes else 0.0

    return ConfigEvaluationSummary(
        config_name=config_name,
        total_cases=len(outcomes),
        corrupted_cases=len(corrupted),
        valid_cases=len(valid),
        true_positives=tp,
        false_positives=fp,
        false_negatives=fn,
        true_negatives=tn,
        precision=round(precision, 4),
        recall=round(recall, 4),
        false_positive_rate=round(fpr, 4),
        evidence_accuracy=round(evidence_accuracy, 4),
        reproduction_rate=round(reproduction_rate, 4),
        retrieval_recall=round(retrieval_recall, 4),
        citation_grounding_rate=round(grounding_rate, 4),
        avg_latency_ms=round(avg_latency, 2),
    )


def run_benchmark(
    *,
    benchmark_dir: Path | None = None,
    repo_root: Path | None = None,
    configs: Sequence[str] = DEFAULT_CONFIGS,
    output_path: Path | None = None,
    llm_mode: LlmMode = "auto",
    sandbox_mode: SandboxMode = "auto",
    settings: Settings | None = None,
) -> BenchmarkExecutionReport:
    """Load the published benchmark dataset and execute requested evaluation configs."""
    unknown = [name for name in configs if name not in CONFIG_REGISTRY]
    if unknown:
        raise ValueError(
            f"Unknown benchmark config(s): {unknown}. Available: {sorted(CONFIG_REGISTRY)}"
        )

    dataset = load_benchmark_dataset(benchmark_dir)
    resolved_root = Path(repo_root) if repo_root is not None else default_repo_root()
    cfg = settings or Settings(
        EMBEDDING_BACKEND="local",
        RERANKER_BACKEND="local",
        NEO4J_BACKEND="memory",
        QDRANT_LOCATION=":memory:",
    )
    resolved_llm = resolve_llm_mode(llm_mode, cfg)
    if sandbox_mode == "auto":
        resolved_sandbox = "docker" if check_docker_sandbox_available(cfg.sandbox_image) else "mock"
    else:
        resolved_sandbox = sandbox_mode

    ctx = _BenchmarkRunContext(
        repo_root=resolved_root,
        llm_mode=resolved_llm,
        sandbox_mode=resolved_sandbox,
        settings=cfg,
        repo_cache={},
        workflow_cache={},
        pure_rag_retrievers={},
        full_rag_retrievers={},
    )
    gt_rag_files = {
        item.case.case_id: item.ground_truth.relevant_rag_files for item in dataset.cases
    }

    summaries: list[ConfigEvaluationSummary] = []
    all_outcomes: list[ConfigCaseOutcome] = []

    for config_name in configs:
        evaluator = CONFIG_REGISTRY[config_name]
        config_outcomes = [evaluator(item, dataset, ctx) for item in dataset.cases]
        all_outcomes.extend(config_outcomes)
        summaries.append(
            summarize_config_outcomes(
                config_name,
                config_outcomes,
                ground_truth_by_id=gt_rag_files,
            )
        )

    report = BenchmarkExecutionReport(
        benchmark_version=dataset.benchmark_version,
        total_cases=len(dataset.cases),
        configs_run=list(configs),
        summaries=summaries,
        outcomes=all_outcomes,
    )

    if output_path is not None:
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(report.model_dump_json(indent=2), encoding="utf-8")

    return report


def format_report_table(report: BenchmarkExecutionReport) -> str:
    """Format a compact console summary table across all executed configurations."""
    lines = [
        f"NeuroAudit Benchmark v{report.benchmark_version} ({report.total_cases} cases)",
        "-" * 114,
        f"{'Config':<25} {'TP':>3} {'FP':>3} {'FN':>3} {'TN':>3} "
        f"{'Prec':>6} {'Rec':>6} {'FPR':>6} {'Evid':>6} {'Repro':>6} {'RetR':>6} {'AvgMs':>8}",
        "-" * 114,
    ]
    for s in report.summaries:
        lines.append(
            f"{s.config_name:<25} {s.true_positives:>3} {s.false_positives:>3} "
            f"{s.false_negatives:>3} {s.true_negatives:>3} "
            f"{s.precision:>6.2f} {s.recall:>6.2f} {s.false_positive_rate:>6.2f} "
            f"{s.evidence_accuracy:>6.2f} {s.reproduction_rate:>6.2f} {s.retrieval_recall:>6.2f} "
            f"{s.avg_latency_ms:>8.1f}"
        )
    lines.append("-" * 114)
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for running NeuroAudit benchmark suites."""
    parser = argparse.ArgumentParser(
        description="Run NeuroAudit semantic error detection benchmarks (Configs A-D)."
    )
    parser.add_argument(
        "--benchmark-dir",
        type=Path,
        default=None,
        help="Path to benchmark directory (defaults to <repo>/benchmark).",
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=None,
        help="Path to git repository root containing demo/chargesphere.",
    )
    parser.add_argument(
        "--configs",
        nargs="+",
        default=list(DEFAULT_CONFIGS),
        choices=sorted(CONFIG_REGISTRY.keys()),
        help="Evaluation configurations to execute (defaults to all four: A-D).",
    )
    parser.add_argument(
        "--llm-mode",
        default="auto",
        choices=("auto", "offline", "gemini"),
        help="LLM mode for Configs C & D ('auto' uses Gemini if configured, else offline reproducible).",
    )
    parser.add_argument(
        "--sandbox-mode",
        default="auto",
        choices=("auto", "docker", "mock"),
        help="Sandbox execution mode for Config D ('auto' uses live Docker if image exists).",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="Validate dataset integrity and list all published cases without running detectors.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Optional JSON file path to write full benchmark report.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print full JSON report to stdout instead of summary table.",
    )

    args = parser.parse_args(argv)
    if args.list:
        dataset = load_benchmark_dataset(args.benchmark_dir)
        payload = {
            "benchmark_version": dataset.benchmark_version,
            "total_cases": len(dataset.cases),
            "categories": dataset.categories,
            "cases": [
                {
                    "case_id": item.case.case_id,
                    "is_corrupted": item.case.is_corrupted,
                    "expected_category": item.ground_truth.expected_category,
                    "repo_ref": item.case.repo_ref,
                }
                for item in dataset.cases
            ],
        }
        print(json.dumps(payload, indent=2))
        return 0

    report = run_benchmark(
        benchmark_dir=args.benchmark_dir,
        repo_root=args.repo_root,
        configs=args.configs,
        output_path=args.output,
        llm_mode=args.llm_mode,
        sandbox_mode=args.sandbox_mode,
    )
    if args.json:
        print(report.model_dump_json(indent=2))
    else:
        print(format_report_table(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
