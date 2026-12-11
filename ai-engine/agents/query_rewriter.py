"""Deterministic query rewriting from a CandidateFinding for hybrid RAG retrieval."""

from __future__ import annotations

from detection.models import CandidateFinding


def rewrite_finding_queries(finding: CandidateFinding) -> list[str]:
    """Generate focused producer, consumer, and contract queries from a finding."""
    producer = finding.services[0] if finding.services else ""
    consumer = finding.services[-1] if len(finding.services) > 1 else ""

    queries = [
        f"{producer} {finding.event} {finding.field} {finding.producer_unit} producer".strip(),
        f"{consumer} {finding.event} {finding.field} {finding.consumer_unit} consumer listener".strip(),
        f"{finding.topic} {finding.field} {finding.producer_unit} {finding.consumer_unit} unit calculation".strip(),
    ]
    # Deduplicate while preserving order.
    deduped: list[str] = []
    for q in queries:
        normalized = " ".join(q.split())
        if normalized and normalized not in deduped:
            deduped.append(normalized)
    return deduped
