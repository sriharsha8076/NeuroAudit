"""Executable NeuroAudit benchmark runner for published valid/corrupted event streams."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable, Sequence

from detection.models import DetectionResult
from detection.runner import run_deterministic_detection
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
from ingestion.ingestor import ingest_zip_bytes
from project_intelligence import extract_project_model

DEFAULT_CONFIGS: tuple[str, ...] = ("json_schema_only", "deterministic_rules")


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


def _run_repo_detection(repo_root: Path, repo_ref: str) -> DetectionResult:
    """Ingest demo/chargesphere from repo_ref and execute deterministic semantic detectors."""
    zip_bytes = export_repo_ref_zip(repo_root, repo_ref, subpath="demo/chargesphere")
    inventory = ingest_zip_bytes(
        zip_bytes,
        source_name=f"chargesphere-{repo_ref.replace('/', '_')}.zip",
        project_id=f"bench-{repo_ref.replace('/', '_')}",
    )
    model = extract_project_model(inventory)
    return run_deterministic_detection(model)


def _evaluate_json_schema_only(
    item: LoadedBenchmarkCase,
    dataset: BenchmarkDataset,
    _repo_root: Path,
    _detection_cache: dict[str, tuple[DetectionResult, float]],
) -> ConfigCaseOutcome:
    """Config A baseline: validate payload structure against Draft 2020-12 JSON Schema only."""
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
    repo_root: Path,
    detection_cache: dict[str, tuple[DetectionResult, float]],
) -> ConfigCaseOutcome:
    """Config B: deterministic semantic detectors over extracted ProjectModel + schema check."""
    repo_ref = item.case.repo_ref
    if repo_ref in detection_cache:
        detection, cached_ms = detection_cache[repo_ref]
        elapsed_ms = cached_ms
    else:
        start = time.perf_counter()
        detection = _run_repo_detection(repo_root, repo_ref)
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        detection_cache[repo_ref] = (detection, elapsed_ms)

    schema_valid = len(validate_case_events_against_schemas(item.case, dataset.schemas)) == 0
    predicted_categories = sorted({finding.category for finding in detection.findings})
    predicted_positive = len(detection.findings) > 0
    expected_cat = item.ground_truth.expected_category

    if item.case.is_corrupted:
        matched = expected_cat in predicted_categories if expected_cat else False
        matching_findings = [f for f in detection.findings if f.category == expected_cat]
        found_basenames = sorted(
            {
                Path(ev.file_path.replace("\\", "/")).name
                for finding in matching_findings
                for ev in finding.evidence
            }
        )
        expected_files = item.ground_truth.expected_evidence_files
        evidence_hit = bool(expected_files) and all(
            req in found_basenames for req in expected_files
        )
    else:
        matched = not predicted_positive
        found_basenames = sorted(
            {
                Path(ev.file_path.replace("\\", "/")).name
                for finding in detection.findings
                for ev in finding.evidence
            }
        )
        evidence_hit = not predicted_positive

    return ConfigCaseOutcome(
        config_name="deterministic_rules",
        case_id=item.case.case_id,
        repo_ref=repo_ref,
        is_corrupted=item.case.is_corrupted,
        expected_category=expected_cat,
        predicted_positive=predicted_positive,
        predicted_categories=predicted_categories,
        matched_expected_category=matched,
        evidence_files_found=found_basenames,
        evidence_hit=evidence_hit,
        schema_valid=schema_valid,
        reproduced=None,
        latency_ms=round(elapsed_ms, 3),
        notes=f"findings={len(detection.findings)} checked_links={detection.checked_links}",
    )


ConfigEvaluator = Callable[
    [
        LoadedBenchmarkCase,
        BenchmarkDataset,
        Path,
        dict[str, tuple[DetectionResult, float]],
    ],
    ConfigCaseOutcome,
]

CONFIG_REGISTRY: dict[str, ConfigEvaluator] = {
    "json_schema_only": _evaluate_json_schema_only,
    "deterministic_rules": _evaluate_deterministic_rules,
}


def summarize_config_outcomes(
    config_name: str,
    outcomes: list[ConfigCaseOutcome],
) -> ConfigEvaluationSummary:
    """Aggregate confusion matrix, rates, evidence hit rate, and latency for a config."""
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
        avg_latency_ms=round(avg_latency, 2),
    )


def run_benchmark(
    *,
    benchmark_dir: Path | None = None,
    repo_root: Path | None = None,
    configs: Sequence[str] = DEFAULT_CONFIGS,
    output_path: Path | None = None,
) -> BenchmarkExecutionReport:
    """Load the published benchmark dataset and execute requested evaluation configs."""
    unknown = [name for name in configs if name not in CONFIG_REGISTRY]
    if unknown:
        raise ValueError(
            f"Unknown benchmark config(s): {unknown}. Available: {sorted(CONFIG_REGISTRY)}"
        )

    dataset = load_benchmark_dataset(benchmark_dir)
    resolved_root = Path(repo_root) if repo_root is not None else default_repo_root()
    detection_cache: dict[str, tuple[DetectionResult, float]] = {}

    summaries: list[ConfigEvaluationSummary] = []
    all_outcomes: list[ConfigCaseOutcome] = []

    for config_name in configs:
        evaluator = CONFIG_REGISTRY[config_name]
        config_outcomes = [
            evaluator(item, dataset, resolved_root, detection_cache)
            for item in dataset.cases
        ]
        all_outcomes.extend(config_outcomes)
        summaries.append(summarize_config_outcomes(config_name, config_outcomes))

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
    """Format a compact console summary table for benchmark runs."""
    lines = [
        f"NeuroAudit Benchmark v{report.benchmark_version} ({report.total_cases} cases)",
        "-" * 92,
        f"{'Config':<22} {'TP':>3} {'FP':>3} {'FN':>3} {'TN':>3} "
        f"{'Prec':>7} {'Recall':>7} {'FPR':>7} {'EvidAcc':>8} {'AvgMs':>8}",
        "-" * 92,
    ]
    for s in report.summaries:
        lines.append(
            f"{s.config_name:<22} {s.true_positives:>3} {s.false_positives:>3} "
            f"{s.false_negatives:>3} {s.true_negatives:>3} "
            f"{s.precision:>7.2f} {s.recall:>7.2f} {s.false_positive_rate:>7.2f} "
            f"{s.evidence_accuracy:>8.2f} {s.avg_latency_ms:>8.1f}"
        )
    lines.append("-" * 92)
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for running NeuroAudit benchmark suites."""
    parser = argparse.ArgumentParser(
        description="Run NeuroAudit semantic error detection benchmarks."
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
        help="Evaluation configurations to execute.",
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
    )
    if args.json:
        print(report.model_dump_json(indent=2))
    else:
        print(format_report_table(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
