"""Pydantic schemas for deterministic CANDIDATE findings and evidence grounding."""

from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field

FindingStatus = Literal["CANDIDATE", "SUSPECTED", "VERIFIED"]
Severity = Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"]


class FindingEvidence(BaseModel):
    """Exact file path and line-range evidence supporting a finding."""

    file_path: str
    line_start: int
    line_end: int
    service: str
    role: Literal["producer", "consumer", "contract", "config"]
    source_kind: str
    detail: str


class CandidateFinding(BaseModel):
    """Evidence-grounded semantic finding emitted by deterministic rules."""

    id: str
    project_id: str | None = None
    status: FindingStatus = "CANDIDATE"
    category: str
    severity: Severity
    services: list[str]
    event: str
    topic: str
    field: str
    producer_unit: str
    consumer_unit: str
    scale_factor: float | None = None
    title: str
    summary: str
    evidence: list[FindingEvidence] = Field(min_length=1)


class DetectionResult(BaseModel):
    """Aggregated deterministic detection output for a ProjectModel."""

    project_id: str | None = None
    findings: list[CandidateFinding] = Field(default_factory=list)
    checked_links: int = 0
    checked_fields: int = 0
