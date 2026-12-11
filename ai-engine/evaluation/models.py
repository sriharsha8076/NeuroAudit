"""Pydantic models for NeuroAudit benchmark datasets, ground truth, and runner outputs."""

from __future__ import annotations

from typing import Any
from pydantic import BaseModel, ConfigDict, Field


class BenchmarkEventItem(BaseModel):
    """Single event emission within a published benchmark stream."""

    model_config = ConfigDict(populate_by_name=True)

    topic: str
    schema_name: str = Field(alias="schema")
    producer_service: str
    consumer_service: str
    payload: dict[str, Any]
    consumer_assumptions: dict[str, Any] = Field(default_factory=dict)


class BenchmarkCase(BaseModel):
    """Benchmark stream case containing metadata, repo ref, and ordered events."""

    case_id: str
    title: str
    is_corrupted: bool
    expected_category: str | None = None
    repo_ref: str
    events: list[BenchmarkEventItem] = Field(min_length=1)


class GroundTruthEntry(BaseModel):
    """Ground-truth annotation for a single benchmark stream case."""

    case_id: str
    file: str
    is_corrupted: bool
    expected_category: str | None = None
    expected_severity: str | None = None
    expected_services: list[str] = Field(default_factory=list)
    expected_topic: str
    expected_field: str
    expected_evidence_files: list[str] = Field(default_factory=list)
    expected_reproduced: bool = False
    relevant_rag_files: list[str] = Field(default_factory=list)


class GroundTruthManifest(BaseModel):
    """Top-level ground-truth manifest published in benchmark/expected_results/ground_truth.json."""

    benchmark_version: str
    categories: list[str] = Field(min_length=1)
    cases: list[GroundTruthEntry] = Field(min_length=1)


class LoadedBenchmarkCase(BaseModel):
    """Paired benchmark event stream and its validated ground-truth entry."""

    case: BenchmarkCase
    ground_truth: GroundTruthEntry


class BenchmarkDataset(BaseModel):
    """Fully validated benchmark dataset with schemas, categories, and loaded cases."""

    benchmark_dir: str
    benchmark_version: str
    categories: list[str]
    schemas: dict[str, dict[str, Any]]
    cases: list[LoadedBenchmarkCase]


class ConfigCaseOutcome(BaseModel):
    """Per-case evaluation result for a single runner configuration."""

    config_name: str
    case_id: str
    repo_ref: str
    is_corrupted: bool
    expected_category: str | None = None
    predicted_positive: bool
    predicted_categories: list[str] = Field(default_factory=list)
    matched_expected_category: bool
    evidence_files_found: list[str] = Field(default_factory=list)
    evidence_hit: bool
    schema_valid: bool | None = None
    reproduced: bool | None = None
    final_status: str | None = None
    retrieved_files: list[str] = Field(default_factory=list)
    retrieved_contexts: list[str] = Field(default_factory=list)
    validated_citations_count: int = 0
    rejected_claims_count: int = 0
    diagnosis_grounded: bool | None = None
    trace_nodes: list[str] = Field(default_factory=list)
    llm_mode: str | None = None
    sandbox_mode: str | None = None
    latency_ms: float
    notes: str | None = None


class ConfigEvaluationSummary(BaseModel):
    """Aggregated evaluation metrics for a single configuration across the dataset."""

    config_name: str
    total_cases: int
    corrupted_cases: int
    valid_cases: int
    true_positives: int
    false_positives: int
    false_negatives: int
    true_negatives: int
    precision: float
    recall: float
    false_positive_rate: float
    evidence_accuracy: float
    reproduction_rate: float = 0.0
    retrieval_recall: float = 0.0
    citation_grounding_rate: float = 0.0
    avg_latency_ms: float


class BenchmarkExecutionReport(BaseModel):
    """Complete execution report produced by benchmark_runner.py."""

    benchmark_version: str
    total_cases: int
    configs_run: list[str]
    summaries: list[ConfigEvaluationSummary]
    outcomes: list[ConfigCaseOutcome]
