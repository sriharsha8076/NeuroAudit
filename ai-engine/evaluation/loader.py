"""Dataset loading, integrity validation, and JSON Schema checks for NeuroAudit benchmarks."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from evaluation.models import (
    BenchmarkCase,
    BenchmarkDataset,
    GroundTruthManifest,
    LoadedBenchmarkCase,
)


def default_benchmark_dir() -> Path:
    """Resolve the repository's top-level benchmark directory."""
    return Path(__file__).resolve().parents[2] / "benchmark"


def load_event_schemas(benchmark_dir: Path) -> dict[str, dict[str, Any]]:
    """Load Draft 2020-12 JSON Schemas from benchmark/event_schemas.json."""
    schema_path = benchmark_dir / "event_schemas.json"
    if not schema_path.is_file():
        raise FileNotFoundError(f"Missing event schemas file: {schema_path}")
    payload = json.loads(schema_path.read_text(encoding="utf-8"))
    schemas = payload.get("schemas")
    if not isinstance(schemas, dict) or not schemas:
        raise ValueError(f"Invalid or empty 'schemas' object in {schema_path}")
    return schemas


def validate_event_payload(
    payload: dict[str, Any],
    schema_name: str,
    schemas: dict[str, dict[str, Any]],
) -> list[str]:
    """Validate a single event payload dict against a named Draft 2020-12 JSON Schema."""
    if schema_name not in schemas:
        return [f"Unknown event schema '{schema_name}'"]
    validator = Draft202012Validator(schemas[schema_name])
    errors = sorted(validator.iter_errors(payload), key=lambda err: list(err.path))
    return [err.message for err in errors]


def validate_case_events_against_schemas(
    case: BenchmarkCase,
    schemas: dict[str, dict[str, Any]],
) -> list[str]:
    """Validate every event payload in a BenchmarkCase against benchmark JSON Schemas."""
    all_errors: list[str] = []
    for index, event in enumerate(case.events):
        errors = validate_event_payload(event.payload, event.schema_name, schemas)
        for msg in errors:
            all_errors.append(f"{case.case_id} event[{index}] ({event.schema_name}): {msg}")
    return all_errors


def load_benchmark_dataset(benchmark_dir: Path | None = None) -> BenchmarkDataset:
    """Load and cross-validate all event streams, JSON Schemas, and ground-truth labels."""
    resolved_dir = Path(benchmark_dir) if benchmark_dir is not None else default_benchmark_dir()
    gt_path = resolved_dir / "expected_results" / "ground_truth.json"
    if not gt_path.is_file():
        raise FileNotFoundError(f"Missing benchmark ground truth file: {gt_path}")

    manifest = GroundTruthManifest.model_validate(
        json.loads(gt_path.read_text(encoding="utf-8"))
    )
    schemas = load_event_schemas(resolved_dir)

    seen_ids: set[str] = set()
    covered_categories: set[str] = set()
    loaded_cases: list[LoadedBenchmarkCase] = []

    for entry in manifest.cases:
        if entry.case_id in seen_ids:
            raise ValueError(f"Duplicate case_id in ground truth: {entry.case_id}")
        seen_ids.add(entry.case_id)

        case_path = resolved_dir / entry.file
        if not case_path.is_file():
            raise FileNotFoundError(f"Missing benchmark case file: {case_path}")

        case = BenchmarkCase.model_validate(
            json.loads(case_path.read_text(encoding="utf-8"))
        )
        if case.case_id != entry.case_id:
            raise ValueError(
                f"Mismatched case_id between ground truth ({entry.case_id}) and {entry.file} ({case.case_id})"
            )
        if case.is_corrupted != entry.is_corrupted:
            raise ValueError(
                f"Mismatched is_corrupted for {entry.case_id}: {case.is_corrupted} vs {entry.is_corrupted}"
            )
        if case.expected_category != entry.expected_category:
            raise ValueError(
                f"Mismatched expected_category for {entry.case_id}: "
                f"{case.expected_category} vs {entry.expected_category}"
            )

        if entry.is_corrupted:
            if not entry.expected_category:
                raise ValueError(f"Corrupted case {entry.case_id} must declare expected_category")
            if entry.expected_category not in manifest.categories:
                raise ValueError(
                    f"Case {entry.case_id} category '{entry.expected_category}' not listed in manifest categories"
                )
            covered_categories.add(entry.expected_category)
        elif entry.expected_category is not None:
            raise ValueError(f"Valid case {entry.case_id} must have expected_category=null")

        for event in case.events:
            if event.schema_name not in schemas:
                raise ValueError(
                    f"Case {entry.case_id} references unknown schema '{event.schema_name}'"
                )

        loaded_cases.append(LoadedBenchmarkCase(case=case, ground_truth=entry))

    missing_categories = [cat for cat in manifest.categories if cat not in covered_categories]
    if missing_categories:
        raise ValueError(f"Benchmark ground truth does not cover categories: {missing_categories}")

    return BenchmarkDataset(
        benchmark_dir=str(resolved_dir),
        benchmark_version=manifest.benchmark_version,
        categories=manifest.categories,
        schemas=schemas,
        cases=loaded_cases,
    )
