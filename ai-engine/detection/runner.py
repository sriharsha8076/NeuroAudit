"""Deterministic detection orchestrator running all registered semantic detectors."""

from __future__ import annotations

from detection.extended_detectors import detect_all_extended_semantics
from detection.models import DetectionResult
from detection.unit_mismatch import detect_unit_mismatches
from project_intelligence.models import ProjectModel


def run_deterministic_detection(model: ProjectModel) -> DetectionResult:
    """Execute deterministic semantic detectors (unit/currency + S13b..S13g) over a ProjectModel."""
    findings = [
        *detect_unit_mismatches(model),
        *detect_all_extended_semantics(model),
    ]
    checked_fields = sum(len(link.shared_fields) for link in model.event_links)
    return DetectionResult(
        project_id=model.project_id,
        findings=findings,
        checked_links=len(model.event_links),
        checked_fields=checked_fields,
    )
