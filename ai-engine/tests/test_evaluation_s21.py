"""Tests for S21 metrics aggregation, RAGAS evaluation, and docs/evaluation-report.md."""

from __future__ import annotations

import json
from pathlib import Path

from evaluation import (
    ALL_CONFIGS,
    BenchmarkExecutionReport,
    FullEvaluationReport,
    compute_full_evaluation_metrics,
    default_benchmark_dir,
    load_benchmark_dataset,
    render_evaluation_report_markdown,
    to_ragas_evaluation_dataset,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
S20_ARTIFACT = REPO_ROOT / "benchmark" / "results" / "s20_four_config_results.json"
S21_METRICS_ARTIFACT = REPO_ROOT / "benchmark" / "results" / "s21_full_metrics.json"
REPORT_MD = REPO_ROOT / "docs" / "evaluation-report.md"


def test_full_metrics_and_ragas_dataset_build_from_s20_results() -> None:
    report = BenchmarkExecutionReport.model_validate(
        json.loads(S20_ARTIFACT.read_text(encoding="utf-8"))
    )
    dataset = load_benchmark_dataset(default_benchmark_dir())

    full = compute_full_evaluation_metrics(
        report,
        dataset,
        build_native_ragas_dataset=True,
    )
    assert full.total_cases == 20
    assert [c.config_name for c in full.configs] == list(ALL_CONFIGS)
    assert len(full.category_matrix) == 8

    for cfg in full.configs:
        assert 0.0 <= cfg.precision <= 1.0
        assert 0.0 <= cfg.recall <= 1.0
        assert 0.0 <= cfg.false_positive_rate <= 1.0
        assert 0.0 <= cfg.evidence_accuracy <= 1.0
        assert 0.0 <= cfg.reproduction_rate <= 1.0
        assert cfg.latency.min_ms <= cfg.latency.median_ms <= cfg.latency.max_ms
        assert cfg.latency.p95_ms >= cfg.latency.median_ms
        assert cfg.ragas.ragas_dataset_rows == 20

    native_ds = to_ragas_evaluation_dataset(report, dataset, "graph_rag_rules_verify")
    assert len(native_ds) == 20
    first = native_ds[0]
    assert first.reference_context_ids
    assert first.retrieved_context_ids
    assert first.retrieved_contexts


def test_evaluation_report_artifacts_match_computed_metrics() -> None:
    assert S21_METRICS_ARTIFACT.is_file(), f"Missing {S21_METRICS_ARTIFACT}"
    assert REPORT_MD.is_file(), f"Missing {REPORT_MD}"

    disk_metrics = FullEvaluationReport.model_validate(
        json.loads(S21_METRICS_ARTIFACT.read_text(encoding="utf-8"))
    )
    report_text = REPORT_MD.read_text(encoding="utf-8")

    expected_rendered = render_evaluation_report_markdown(
        disk_metrics,
        source_artifact="benchmark/results/s20_four_config_results.json",
    )
    assert report_text.strip() == expected_rendered.strip()

    for heading in (
        "## 1. Experimental Setup",
        "## 2. Detection & Verification Effectiveness",
        "## 3. Detection Latency Breakdown",
        "## 4. Per-Category Semantic Bug Coverage",
        "## 5. RAGAS Retrieval & Faithfulness Evaluation",
        "## 6. Honest Limitations & Threats to Validity",
    ):
        assert heading in report_text

    by_name = {c.config_name: c for c in disk_metrics.configs}
    assert by_name["json_schema_only"].recall == 0.0
    assert by_name["deterministic_rules"].recall == 1.0
    assert by_name["hybrid_rag_llm"].precision == 1.0
    assert 0.0 < by_name["hybrid_rag_llm"].recall < 1.0
    assert by_name["graph_rag_rules_verify"].reproduction_rate == 1.0
    assert (
        by_name["graph_rag_rules_verify"].ragas.context_recall_corrupted
        > by_name["hybrid_rag_llm"].ragas.context_recall_corrupted
    )
    assert by_name["graph_rag_rules_verify"].ragas.faithfulness_corrupted == 1.0
