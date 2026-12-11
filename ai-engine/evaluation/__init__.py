"""Benchmark loading, integrity checks, and reproducible multi-config runners."""

from evaluation.benchmark_agents import (
    EvidenceGroundingLLM,
    GeminiRagStreamClassifier,
    LlmMode,
    OfflineRagChunkClassifier,
    RagStreamClassification,
    SandboxMode,
    build_stream_search_query,
    check_docker_sandbox_available,
    resolve_llm_mode,
)
from evaluation.benchmark_runner import (
    ALL_CONFIGS,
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
    "ALL_CONFIGS",
    "BenchmarkCase",
    "BenchmarkDataset",
    "BenchmarkEventItem",
    "BenchmarkExecutionReport",
    "CONFIG_REGISTRY",
    "ConfigCaseOutcome",
    "ConfigEvaluationSummary",
    "DEFAULT_CONFIGS",
    "EvidenceGroundingLLM",
    "GeminiRagStreamClassifier",
    "GroundTruthEntry",
    "GroundTruthManifest",
    "LlmMode",
    "LoadedBenchmarkCase",
    "OfflineRagChunkClassifier",
    "RagStreamClassification",
    "SandboxMode",
    "build_stream_search_query",
    "check_docker_sandbox_available",
    "default_benchmark_dir",
    "load_benchmark_dataset",
    "load_event_schemas",
    "resolve_llm_mode",
    "run_benchmark",
    "summarize_config_outcomes",
    "validate_case_events_against_schemas",
    "validate_event_payload",
]
