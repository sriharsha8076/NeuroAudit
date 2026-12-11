"""Shared deterministic finding ID, evidence conversion, and deduplication helpers."""

from __future__ import annotations

import hashlib
from typing import Literal

from detection.models import FindingEvidence
from project_intelligence.models import EvidenceSpan

FindingRole = Literal["producer", "consumer", "contract", "config"]


def stable_finding_id(
    project_id: str | None,
    category: str,
    scope_key: str,
    producer_service: str,
    consumer_service: str,
    field_name: str,
) -> str:
    """Build a deterministic `NA-...` identifier for a candidate finding."""
    raw = "|".join(
        [
            project_id or "",
            category,
            scope_key,
            producer_service,
            consumer_service,
            field_name,
        ]
    )
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]
    return f"NA-{digest}"


def span_to_evidence(
    span: EvidenceSpan,
    service: str,
    role: FindingRole,
    source_kind: str,
    detail: str | None = None,
) -> FindingEvidence:
    """Convert an extracted EvidenceSpan into a FindingEvidence entry."""
    return FindingEvidence(
        file_path=span.file_path,
        line_start=span.line_start,
        line_end=span.line_end,
        service=service,
        role=role,
        source_kind=source_kind,
        detail=detail or span.detail or source_kind,
    )


def dedupe_evidence(items: list[FindingEvidence]) -> list[FindingEvidence]:
    """Preserve order while deduplicating evidence by `(file_path, line_start, line_end, role)`."""
    deduped: list[FindingEvidence] = []
    seen: set[tuple[str, int, int, str]] = set()
    for item in items:
        key = (item.file_path, item.line_start, item.line_end, item.role)
        if key not in seen:
            seen.add(key)
            deduped.append(item)
    return deduped
