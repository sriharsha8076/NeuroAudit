"""Benchmark loading, integrity checks, and reproducible evaluation runners."""

from evaluation.benchmark_runner import (
    CONFIG_REGISTRY,
    DEFAULT_CONFIGS,
    run_benchmark,
    summarize_config_outcomes,
)
from evaluation.loader import (
    default_benchmark_dir,
    load_benchmark_dataset,
    load_event_schemas,
    validate_case_events_against_schemas,
    validate_event_payload,
)
from evaluation.models import (
    BenchmarkCase,
    BenchmarkDataset,
    BenchmarkEventItem,
    BenchmarkExecutionReport,
    ConfigCaseOutcome,
    ConfigEvaluationSummary,
    GroundTruthEntry,
    GroundTruthManifest,
    LoadedBenchmarkCase,
)

__all__ = [
    "BenchmarkCase",
    "BenchmarkDataset",
    "BenchmarkEventItem",
    "BenchmarkExecutionReport",
    "CONFIG_REGISTRY",
    "ConfigCaseOutcome",
    "ConfigEvaluationSummary",
    "DEFAULT_CONFIGS",
    "GroundTruthEntry",
    "GroundTruthManifest",
    "LoadedBenchmarkCase",
    "default_benchmark_dir",
    "load_benchmark_dataset",
    "load_event_schemas",
    "run_benchmark",
    "summarize_config_outcomes",
    "validate_case_events_against_schemas",
    "validate_event_payload",
]
