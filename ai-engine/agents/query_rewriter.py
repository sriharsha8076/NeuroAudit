"""Deterministic query rewriting from a CandidateFinding for hybrid RAG retrieval."""

from __future__ import annotations

from detection.models import CandidateFinding
from retrieval.rewriter import RagQueryRewriter

_FINDING_REWRITER = RagQueryRewriter()


def rewrite_finding_queries(finding: CandidateFinding) -> list[str]:
    """Generate focused producer, consumer, and contract queries from a finding."""
    return _FINDING_REWRITER.rewrite_finding(finding)
