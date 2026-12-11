"""Tests for S20 four-config benchmark ablation (Configs A-D) and recorded outputs."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

from evaluation import (
    ALL_CONFIGS,
    BenchmarkExecutionReport,
    default_benchmark_dir,
    run_benchmark,
)
from evaluation.benchmark_runner import export_repo_ref_zip
from detection import run_deterministic_detection
from ingestion.ingestor import ingest_zip_bytes
from project_intelligence import extract_project_model
from test_generation import generate_regression_test, run_test_in_sandbox

REPO_ROOT = Path(__file__).resolve().parents[2]
RECORDED_RESULTS_PATH = REPO_ROOT / "benchmark" / "results" / "s20_four_config_results.json"


def _strip_timings(outcomes: list) -> list[tuple]:
    return [
        (
            o.config_name,
            o.case_id,
            o.predicted_positive,
            tuple(o.predicted_categories),
            o.matched_expected_category,
            o.evidence_hit,
            tuple(o.retrieved_files),
            o.reproduced,
            o.validated_citations_count,
            o.final_status,
        )
        for o in outcomes
    ]


def test_all_four_configs_execute_reproducibly_and_compare_cleanly(tmp_path: Path) -> None:
    report1 = run_benchmark(
        benchmark_dir=default_benchmark_dir(),
        repo_root=REPO_ROOT,
        configs=ALL_CONFIGS,
        llm_mode="offline",
        sandbox_mode="mock",
        output_path=tmp_path / "run1.json",
    )
    report2 = run_benchmark(
        benchmark_dir=default_benchmark_dir(),
        repo_root=REPO_ROOT,
        configs=ALL_CONFIGS,
        llm_mode="offline",
        sandbox_mode="mock",
        output_path=tmp_path / "run2.json",
    )

    assert report1.configs_run == [
        "json_schema_only",
        "deterministic_rules",
        "hybrid_rag_llm",
        "graph_rag_rules_verify",
    ]
    assert len(report1.outcomes) == 80
    assert _strip_timings(report1.outcomes) == _strip_timings(report2.outcomes)

    by_name = {s.config_name: s for s in report1.summaries}
    assert by_name["json_schema_only"].recall == 0.0
    assert by_name["json_schema_only"].true_negatives == 10

    assert by_name["deterministic_rules"].recall == 1.0
    assert by_name["deterministic_rules"].precision == 1.0
    assert by_name["deterministic_rules"].reproduction_rate == 0.0

    assert 0.0 < by_name["hybrid_rag_llm"].recall < 1.0
    assert by_name["hybrid_rag_llm"].false_positive_rate == 0.0
    assert by_name["hybrid_rag_llm"].retrieval_recall > 0.0

    full = by_name["graph_rag_rules_verify"]
    assert full.recall == 1.0
    assert full.precision == 1.0
    assert full.false_positive_rate == 0.0
    assert full.evidence_accuracy == 1.0
    assert full.reproduction_rate == 1.0
    assert full.citation_grounding_rate == 1.0
    assert full.retrieval_recall >= by_name["hybrid_rag_llm"].retrieval_recall


def test_extended_contract_tests_reproduce_bug_and_reject_main_in_live_docker() -> None:
    import io
    import zipfile

    main_zip = export_repo_ref_zip(REPO_ROOT, "main", "demo/chargesphere")
    branch_cases = [
        ("bug/currency-mismatch", "CURRENCY_MISMATCH"),
        ("bug/timezone-mismatch", "TIMEZONE_MISMATCH"),
        ("bug/relationship-mismatch", "RELATIONSHIP_MISMATCH"),
        ("bug/business-invariant", "INVARIANT_VIOLATION"),
    ]

    with tempfile.TemporaryDirectory(prefix="neuroaudit_s20_main_") as main_tmp:
        main_dir = Path(main_tmp)
        with zipfile.ZipFile(io.BytesIO(main_zip)) as zf:
            zf.extractall(main_dir)

        for branch, category in branch_cases:
            bug_zip = export_repo_ref_zip(REPO_ROOT, branch, "demo/chargesphere")
            inv = ingest_zip_bytes(bug_zip, project_id=f"s20-{category.lower()}")
            model = extract_project_model(inv)
            findings = [f for f in run_deterministic_detection(model).findings if f.category == category]
            assert findings, f"Expected finding {category} on {branch}"
            gen = generate_regression_test(findings[0], project_model=model)

            with tempfile.TemporaryDirectory(prefix=f"neuroaudit_s20_{category}_") as bug_tmp:
                bug_dir = Path(bug_tmp)
                with zipfile.ZipFile(io.BytesIO(bug_zip)) as zf:
                    zf.extractall(bug_dir)
                bug_res = run_test_in_sandbox(bug_dir, gen)
                assert bug_res.reproduced is True, f"{category} bug stdout/stderr: {bug_res.stdout} {bug_res.stderr}"
                assert bug_res.resulting_status == "VERIFIED"

            clean_res = run_test_in_sandbox(main_dir, gen)
            assert clean_res.reproduced is False
            assert clean_res.resulting_status == "SUSPECTED"


def test_top_level_cli_executes_all_four_configs(tmp_path: Path) -> None:
    out_file = tmp_path / "cli_four_configs.json"
    script_path = REPO_ROOT / "benchmark" / "benchmark_runner.py"
    proc = subprocess.run(
        [
            sys.executable,
            str(script_path),
            "--llm-mode",
            "offline",
            "--sandbox-mode",
            "mock",
            "--output",
            str(out_file),
            "--json",
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    report = BenchmarkExecutionReport.model_validate(json.loads(proc.stdout))
    assert len(report.summaries) == 4
    assert out_file.is_file()


def test_recorded_s20_four_config_artifact_exists_and_uses_live_sandbox() -> None:
    assert RECORDED_RESULTS_PATH.is_file(), f"Missing recorded artifact {RECORDED_RESULTS_PATH}"
    report = BenchmarkExecutionReport.model_validate(
        json.loads(RECORDED_RESULTS_PATH.read_text(encoding="utf-8"))
    )
    assert report.configs_run == list(ALL_CONFIGS)
    assert len(report.outcomes) == 80

    by_name = {s.config_name: s for s in report.summaries}
    assert by_name["graph_rag_rules_verify"].reproduction_rate == 1.0
    corrupted_d = [
        o for o in report.outcomes if o.config_name == "graph_rag_rules_verify" and o.is_corrupted
    ]
    assert all(o.final_status == "VERIFIED" and o.sandbox_mode == "docker" for o in corrupted_d)
