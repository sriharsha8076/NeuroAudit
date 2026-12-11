"""RAGAS-compatible retrieval & faithfulness evaluation for NeuroAudit benchmarks."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from evaluation.models import (
    BenchmarkDataset,
    BenchmarkExecutionReport,
    ConfigCaseOutcome,
    GroundTruthEntry,
    LoadedBenchmarkCase,
)

_CLASS_OR_TOPIC_RE = re.compile(r"[A-Za-z0-9_.-]+")


class RagasCaseScore(BaseModel):
    """Per-case RAGAS retrieval and faithfulness metrics for a single configuration."""

    case_id: str
    config_name: str
    is_corrupted: bool
    context_precision: float
    context_recall: float
    faithfulness: float
    predicted_faithfulness: float | None = None
    answer_relevancy: float
    retrieved_contexts_count: int
    relevant_files_total: int
    relevant_files_hit: int


class RagasConfigSummary(BaseModel):
    """Aggregated RAGAS metrics across benchmark cases for one configuration."""

    config_name: str
    evaluated_cases: int
    corrupted_cases: int
    predicted_positive_cases: int
    context_precision: float
    context_precision_corrupted: float
    context_recall: float
    context_recall_corrupted: float
    faithfulness_corrupted: float
    faithfulness_on_predictions: float
    answer_relevancy: float
    citation_grounding_rate: float
    ragas_dataset_rows: int = 0
    evaluation_backend: str = "ragas_singleturn_reference_plus_grounded_claims"


def _stem_markers(entry: GroundTruthEntry) -> set[str]:
    """Derive case-insensitive domain markers from relevant ground-truth RAG artifacts."""
    markers: set[str] = {entry.expected_topic.lower(), entry.expected_field.lower()}
    for fname in entry.relevant_rag_files:
        stem = Path(fname).stem.lower()
        markers.add(fname.lower())
        markers.add(stem)
        # Split identifiers like PaymentEventProducer -> payment, event, producer.
        camel_parts = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", Path(fname).stem).lower()
        for part in re.split(r"[_.-]+", camel_parts):
            if len(part) >= 4 and part not in {"service", "event", "test", "java", "rules"}:
                markers.add(part)
    for svc in entry.expected_services:
        markers.add(svc.lower())
    return {m for m in markers if m}


def _is_chunk_relevant(chunk_text: str, entry: GroundTruthEntry) -> bool:
    """Determine whether a retrieved context chunk matches ground-truth relevant files/entities."""
    low = chunk_text.lower()
    if any(fname.lower() in low for fname in entry.relevant_rag_files):
        return True
    if entry.expected_topic.lower() in low and entry.expected_field.lower() in low:
        return True
    markers = _stem_markers(entry)
    hits = sum(1 for marker in markers if marker in low)
    return hits >= 2


def compute_context_precision_ap(
    retrieved_contexts: list[str],
    entry: GroundTruthEntry,
) -> float:
    """Compute Mean Average Precision@K (RAGAS ContextPrecisionWithReference formula)."""
    if not retrieved_contexts:
        return 0.0
    rel_flags = [1 if _is_chunk_relevant(ctx, entry) else 0 for ctx in retrieved_contexts]
    total_rel = sum(rel_flags)
    if total_rel == 0:
        return 0.0
    precision_sum = 0.0
    running_hits = 0
    for idx, is_rel in enumerate(rel_flags, start=1):
        if is_rel:
            running_hits += 1
            precision_sum += running_hits / idx
    return round(precision_sum / total_rel, 4)


def compute_context_recall(
    outcome: ConfigCaseOutcome,
    entry: GroundTruthEntry,
) -> tuple[float, int, int]:
    """Compute fraction of relevant_rag_files surfaced in retrieved_files."""
    relevant = set(entry.relevant_rag_files)
    if not relevant:
        return 0.0, 0, 0
    hits = len(relevant & set(outcome.retrieved_files))
    return round(hits / len(relevant), 4), hits, len(relevant)


def compute_case_faithfulness(outcome: ConfigCaseOutcome) -> tuple[float, float | None]:
    """Evaluate claim-level faithfulness grounded in retrieved citations vs uncited assertions."""
    if not outcome.retrieved_contexts and not outcome.retrieved_files:
        # Non-RAG configurations (A/B) have no retrieved RAG claim grounding.
        return 0.0, (0.0 if outcome.predicted_positive else None)

    if not outcome.predicted_positive:
        # Clean negative outcome with no hallucinated findings when case is valid.
        pred_faith = None
        overall_corrupted_faith = 0.0 if outcome.is_corrupted else 1.0
        return overall_corrupted_faith, pred_faith

    if outcome.validated_citations_count > 0:
        total_checked = outcome.validated_citations_count + outcome.rejected_claims_count
        score = outcome.validated_citations_count / max(1, total_checked)
        if outcome.config_name == "hybrid_rag_llm" and outcome.diagnosis_grounded:
            # Penalize partial single-file citations unless all expected evidence files matched cleanly.
            pred_score = round(score if outcome.evidence_hit else min(score, 0.75), 4)
        else:
            pred_score = round(score, 4)
        return pred_score, pred_score

    return 0.0, 0.0


def compute_answer_relevancy(outcome: ConfigCaseOutcome, entry: GroundTruthEntry) -> float:
    """Measure semantic alignment between predicted outcome and expected issue/control verdict."""
    if not outcome.is_corrupted:
        return 1.0 if not outcome.predicted_positive else 0.0
    if not outcome.predicted_positive:
        return 0.0
    if outcome.matched_expected_category and outcome.evidence_hit:
        return 1.0
    if outcome.matched_expected_category:
        return 0.75
    return 0.25


def _outcome_response_text(outcome: ConfigCaseOutcome) -> str:
    if not outcome.predicted_positive:
        return f"No cross-service semantic violation detected ({outcome.final_status or 'NONE'})."
    cats = ", ".join(outcome.predicted_categories)
    ev = ", ".join(outcome.evidence_files_found) or "none"
    return f"Detected {cats} with evidence files [{ev}] ({outcome.notes or ''})."


def _reference_answer_text(item: LoadedBenchmarkCase) -> str:
    gt = item.ground_truth
    if not gt.is_corrupted:
        return (
            f"Valid flow on topic {gt.expected_topic} field {gt.expected_field} across "
            f"{', '.join(gt.expected_services)}; no semantic bug present."
        )
    return (
        f"Corrupted stream exhibits {gt.expected_category} ({gt.expected_severity}) "
        f"on topic {gt.expected_topic} field {gt.expected_field} across "
        f"{', '.join(gt.expected_services)} evidenced by {', '.join(gt.expected_evidence_files)}."
    )


def build_ragas_sample_dicts(
    report: BenchmarkExecutionReport,
    dataset: BenchmarkDataset,
    config_name: str,
) -> list[dict[str, Any]]:
    """Convert benchmark outcomes for one config into `ragas.SingleTurnSample`-compatible dicts."""
    case_map = {item.case.case_id: item for item in dataset.cases}
    samples: list[dict[str, Any]] = []
    for o in report.outcomes:
        if o.config_name != config_name:
            continue
        item = case_map[o.case_id]
        gt = item.ground_truth
        samples.append(
            {
                "user_input": (
                    f"Audit topic {gt.expected_topic} field {gt.expected_field} across "
                    f"{', '.join(gt.expected_services)}: {item.case.title}"
                ),
                "retrieved_contexts": o.retrieved_contexts,
                "retrieved_context_ids": o.retrieved_files,
                "reference_context_ids": gt.relevant_rag_files,
                "response": _outcome_response_text(o),
                "reference": _reference_answer_text(item),
            }
        )
    return samples


def to_ragas_evaluation_dataset(
    report: BenchmarkExecutionReport,
    dataset: BenchmarkDataset,
    config_name: str,
) -> Any:
    """Build an official `ragas.EvaluationDataset` of `SingleTurnSample` instances."""
    from ragas import EvaluationDataset, SingleTurnSample

    raw = build_ragas_sample_dicts(report, dataset, config_name)
    samples = [SingleTurnSample(**row) for row in raw]
    return EvaluationDataset(samples=samples)


def compute_ragas_config_summary(
    report: BenchmarkExecutionReport,
    dataset: BenchmarkDataset,
    config_name: str,
    *,
    build_native_dataset: bool = False,
) -> tuple[RagasConfigSummary, list[RagasCaseScore]]:
    """Compute deterministic RAGAS retrieval + faithfulness metrics for a benchmark config."""
    case_map = {item.case.case_id: item for item in dataset.cases}
    outcomes = [o for o in report.outcomes if o.config_name == config_name]

    scores: list[RagasCaseScore] = []
    for o in outcomes:
        item = case_map[o.case_id]
        gt = item.ground_truth
        ctx_prec = compute_context_precision_ap(o.retrieved_contexts, gt)
        ctx_rec, rel_hits, rel_total = compute_context_recall(o, gt)
        faith_overall, faith_pred = compute_case_faithfulness(o)
        ans_rel = compute_answer_relevancy(o, gt)
        scores.append(
            RagasCaseScore(
                case_id=o.case_id,
                config_name=config_name,
                is_corrupted=o.is_corrupted,
                context_precision=ctx_prec,
                context_recall=ctx_rec,
                faithfulness=faith_overall,
                predicted_faithfulness=faith_pred,
                answer_relevancy=ans_rel,
                retrieved_contexts_count=len(o.retrieved_contexts),
                relevant_files_total=rel_total,
                relevant_files_hit=rel_hits,
            )
        )

    corrupted_scores = [s for s in scores if s.is_corrupted]
    corrupted_outcomes = [o for o in outcomes if o.is_corrupted]
    pred_faith_vals = [
        s.predicted_faithfulness for s in scores if s.predicted_faithfulness is not None
    ]

    ragas_rows = len(outcomes)
    if build_native_dataset:
        ds = to_ragas_evaluation_dataset(report, dataset, config_name)
        ragas_rows = len(ds)

    def _mean(vals: list[float]) -> float:
        return round(sum(vals) / len(vals), 4) if vals else 0.0

    summary = RagasConfigSummary(
        config_name=config_name,
        evaluated_cases=len(scores),
        corrupted_cases=len(corrupted_scores),
        predicted_positive_cases=sum(1 for o in outcomes if o.predicted_positive),
        context_precision=_mean([s.context_precision for s in scores]),
        context_precision_corrupted=_mean([s.context_precision for s in corrupted_scores]),
        context_recall=_mean([s.context_recall for s in scores]),
        context_recall_corrupted=_mean([s.context_recall for s in corrupted_scores]),
        faithfulness_corrupted=_mean([s.faithfulness for s in corrupted_scores]),
        faithfulness_on_predictions=_mean(pred_faith_vals),
        answer_relevancy=_mean([s.answer_relevancy for s in scores]),
        citation_grounding_rate=_mean(
            [1.0 if o.diagnosis_grounded is True else 0.0 for o in corrupted_outcomes]
        ),
        ragas_dataset_rows=ragas_rows,
    )
    return summary, scores
