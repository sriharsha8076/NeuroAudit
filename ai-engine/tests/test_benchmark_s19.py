"""Tests for S19 published benchmark dataset, ground truth, JSON schemas, and runner."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from evaluation import (
    BenchmarkExecutionReport,
    default_benchmark_dir,
    load_benchmark_dataset,
    run_benchmark,
    validate_case_events_against_schemas,
    validate_event_payload,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
EXPECTED_EIGHT_CATEGORIES = {
    "UNIT_MISMATCH",
    "CURRENCY_MISMATCH",
    "TIMEZONE_MISMATCH",
    "STATE_TRANSITION_MISMATCH",
    "EVENT_ORDERING_VIOLATION",
    "IDEMPOTENCY_MISSING",
    "RELATIONSHIP_MISMATCH",
    "INVARIANT_VIOLATION",
}


def test_benchmark_dataset_loads_all_categories_and_pairs() -> None:
    dataset = load_benchmark_dataset(default_benchmark_dir())

    assert dataset.benchmark_version == "1.0.0"
    assert set(dataset.categories) == EXPECTED_EIGHT_CATEGORIES
    assert len(dataset.cases) == 20

    corrupted = [item for item in dataset.cases if item.case.is_corrupted]
    valid = [item for item in dataset.cases if not item.case.is_corrupted]
    assert len(corrupted) == 10
    assert len(valid) == 10

    covered = {item.ground_truth.expected_category for item in corrupted}
    assert covered == EXPECTED_EIGHT_CATEGORIES

    for item in corrupted:
        assert item.ground_truth.expected_evidence_files
        assert item.ground_truth.expected_services
        assert item.case.repo_ref.startswith("bug/")

    for item in valid:
        assert item.case.expected_category is None
        assert item.ground_truth.expected_category is None
        assert item.case.repo_ref == "main"


def test_all_benchmark_streams_pass_json_schema_validation() -> None:
    dataset = load_benchmark_dataset(default_benchmark_dir())

    for item in dataset.cases:
        errors = validate_case_events_against_schemas(item.case, dataset.schemas)
        assert errors == [], f"Unexpected JSON Schema failure in {item.case.case_id}: {errors}"

    # Negative sanity check: confirm Draft 2020-12 schema catches genuine structural violations.
    bad_payload = {
        "stationId": "STN-999",
        "sessionId": "SESS-BAD",
        "energy": -5,
        "unit": "kWh",
    }
    schema_errors = validate_event_payload(bad_payload, "EnergyConsumedEvent", dataset.schemas)
    assert len(schema_errors) >= 2


def test_load_benchmark_dataset_rejects_missing_case_file(tmp_path: Path) -> None:
    bench_dir = tmp_path / "benchmark"
    (bench_dir / "expected_results").mkdir(parents=True)
    (bench_dir / "event_schemas.json").write_text(
        json.dumps({"schemas": {"EnergyConsumedEvent": {"type": "object"}}}),
        encoding="utf-8",
    )
    (bench_dir / "expected_results" / "ground_truth.json").write_text(
        json.dumps(
            {
                "benchmark_version": "1.0.0",
                "categories": ["UNIT_MISMATCH"],
                "cases": [
                    {
                        "case_id": "missing-case",
                        "file": "corrupted_events/does-not-exist.json",
                        "is_corrupted": True,
                        "expected_category": "UNIT_MISMATCH",
                        "expected_topic": "energy.consumed",
                        "expected_field": "energy",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(FileNotFoundError, match="Missing benchmark case file"):
        load_benchmark_dataset(bench_dir)


def test_benchmark_runner_executes_configs_end_to_end(tmp_path: Path) -> None:
    out_file = tmp_path / "bench_report.json"
    report = run_benchmark(
        benchmark_dir=default_benchmark_dir(),
        repo_root=REPO_ROOT,
        configs=("json_schema_only", "deterministic_rules"),
        output_path=out_file,
    )

    assert report.total_cases == 20
    assert report.configs_run == ["json_schema_only", "deterministic_rules"]
    assert out_file.is_file()

    parsed_disk = BenchmarkExecutionReport.model_validate(
        json.loads(out_file.read_text(encoding="utf-8"))
    )
    assert len(parsed_disk.outcomes) == 40

    summary_map = {summary.config_name: summary for summary in report.summaries}
    schema_summary = summary_map["json_schema_only"]
    assert schema_summary.true_positives == 0
    assert schema_summary.false_negatives == 10
    assert schema_summary.true_negatives == 10
    assert schema_summary.false_positives == 0
    assert schema_summary.recall == 0.0

    rules_summary = summary_map["deterministic_rules"]
    assert rules_summary.true_positives == 10
    assert rules_summary.false_positives == 0
    assert rules_summary.false_negatives == 0
    assert rules_summary.true_negatives == 10
    assert rules_summary.precision == 1.0
    assert rules_summary.recall == 1.0
    assert rules_summary.false_positive_rate == 0.0
    assert rules_summary.evidence_accuracy == 1.0


def test_top_level_benchmark_runner_cli_script() -> None:
    script_path = REPO_ROOT / "benchmark" / "benchmark_runner.py"
    completed = subprocess.run(
        [
            sys.executable,
            str(script_path),
            "--configs",
            "json_schema_only",
            "deterministic_rules",
            "--json",
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    report = BenchmarkExecutionReport.model_validate(json.loads(completed.stdout))
    assert report.total_cases == 20
    assert len(report.summaries) == 2
