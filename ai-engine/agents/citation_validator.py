"""Strict claim-level citation validator rejecting uncited or hallucinated claims."""

from __future__ import annotations

from agents.models import CitationRef, ClaimWithCitation, DiagnosisOutput
from detection.models import CandidateFinding
from retrieval.models import RetrievedChunk


class EvidenceBoundError(ValueError):
    """Raised when LLM output contains uncited claims or hallucinated file/line spans."""


def build_allowed_spans(
    finding: CandidateFinding,
    retrieved_chunks: list[RetrievedChunk],
) -> list[tuple[str, int, int]]:
    """Collect valid (file_path, line_start, line_end) spans from retrieved evidence."""
    spans: list[tuple[str, int, int]] = []
    for ev in finding.evidence:
        spans.append((ev.file_path, ev.line_start, ev.line_end))
    for hit in retrieved_chunks:
        c = hit.chunk
        spans.append((c.file_path, c.line_start, c.line_end))
    return spans


def is_citation_grounded(
    citation: CitationRef,
    allowed_spans: list[tuple[str, int, int]],
) -> bool:
    """Verify citation file and line range fall inside an allowed retrieved span."""
    if citation.line_start < 1 or citation.line_end < citation.line_start:
        return False
    for file_path, ev_start, ev_end in allowed_spans:
        if citation.file_path == file_path and ev_start <= citation.line_start and citation.line_end <= ev_end:
            return True
    return False


def _filter_grounded_citations(
    citations: list[CitationRef],
    allowed_spans: list[tuple[str, int, int]],
) -> list[CitationRef]:
    return [c for c in citations if is_citation_grounded(c, allowed_spans)]


def validate_diagnosis_citations(
    diagnosis: DiagnosisOutput,
    finding: CandidateFinding,
    retrieved_chunks: list[RetrievedChunk],
    *,
    strict_optional_claims: bool = False,
) -> tuple[DiagnosisOutput, int, list[str]]:
    """Validate every diagnosis claim against retrieved evidence, rejecting uncited claims."""
    allowed_spans = build_allowed_spans(finding, retrieved_chunks)
    if not allowed_spans:
        raise EvidenceBoundError("Cannot validate diagnosis without retrieved evidence spans")

    validated_count = 0
    rejected_claims: list[str] = []

    required_sections: dict[str, ClaimWithCitation] = {}
    for field_name in ("what", "origin", "impact", "why"):
        claim_obj: ClaimWithCitation = getattr(diagnosis, field_name)
        valid_cits = _filter_grounded_citations(claim_obj.citations, allowed_spans)
        if not valid_cits:
            raise EvidenceBoundError(
                f"Section '{field_name}' has no grounded citations matching retrieved evidence"
            )
        validated_count += len(valid_cits)
        required_sections[field_name] = ClaimWithCitation(
            claim=claim_obj.claim,
            citations=valid_cits,
        )

    fix_cits = _filter_grounded_citations(diagnosis.fix.citations, allowed_spans)
    if not fix_cits:
        raise EvidenceBoundError(
            "Section 'fix' has no grounded citations matching retrieved evidence"
        )
    validated_count += len(fix_cits)
    validated_fix = diagnosis.fix.model_copy(
        update={
            "citations": fix_cits,
            "requires_human_approval": True,
        }
    )

    validated_claims: list[ClaimWithCitation] = []
    for extra in diagnosis.claims:
        valid_cits = _filter_grounded_citations(extra.citations, allowed_spans)
        if not valid_cits:
            if strict_optional_claims:
                raise EvidenceBoundError(
                    f"Claim rejected due to missing/ungrounded citations: {extra.claim}"
                )
            rejected_claims.append(extra.claim)
            continue
        validated_count += len(valid_cits)
        validated_claims.append(ClaimWithCitation(claim=extra.claim, citations=valid_cits))

    validated = DiagnosisOutput(
        what=required_sections["what"],
        origin=required_sections["origin"],
        impact=required_sections["impact"],
        why=required_sections["why"],
        fix=validated_fix,
        confidence=diagnosis.confidence,
        claims=validated_claims,
    )
    return validated, validated_count, rejected_claims
