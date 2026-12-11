"""Deterministic cross-service unit-mismatch detector."""

from __future__ import annotations

import hashlib

from detection.models import CandidateFinding, FindingEvidence
from project_intelligence.models import EventLinkInfo, ProjectModel, UnitSignal
from semantic_rules.unit_rules import evaluate_unit_pair


def _stable_finding_id(
    project_id: str | None,
    category: str,
    topic: str,
    producer_service: str,
    consumer_service: str,
    field_name: str,
) -> str:
    raw = "|".join(
        [
            project_id or "",
            category,
            topic,
            producer_service,
            consumer_service,
            field_name,
        ]
    )
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]
    return f"NA-{digest}"


def _signal_to_evidence(
    sig: UnitSignal,
    service: str,
    role: str,
) -> FindingEvidence:
    return FindingEvidence(
        file_path=sig.evidence.file_path,
        line_start=sig.evidence.line_start,
        line_end=sig.evidence.line_end,
        service=service,
        role=role,  # type: ignore[arg-type]
        source_kind=sig.source_kind,
        detail=sig.detail,
    )


def _collect_link_evidence(
    link: EventLinkInfo,
    producer_signals: list[UnitSignal],
    consumer_signals: list[UnitSignal],
) -> list[FindingEvidence]:
    raw_items: list[FindingEvidence] = []

    for sig in producer_signals:
        raw_items.append(_signal_to_evidence(sig, link.producer_service, "producer"))
    for sig in consumer_signals:
        raw_items.append(_signal_to_evidence(sig, link.consumer_service, "consumer"))

    # Fall back to link-level evidence if one side had fewer explicit signals.
    for ev in link.evidence:
        if ev.file_path:
            role = (
                "producer"
                if link.producer_service in ev.file_path
                else ("consumer" if link.consumer_service in ev.file_path else "contract")
            )
            svc = (
                link.producer_service
                if role == "producer"
                else (link.consumer_service if role == "consumer" else link.producer_service)
            )
            raw_items.append(
                FindingEvidence(
                    file_path=ev.file_path,
                    line_start=ev.line_start,
                    line_end=ev.line_end,
                    service=svc,
                    role=role,  # type: ignore[arg-type]
                    source_kind="event_link",
                    detail=ev.detail or f"Topic link {link.topic}",
                )
            )

    deduped: list[FindingEvidence] = []
    seen: set[tuple[str, int, int, str]] = set()
    for item in raw_items:
        key = (item.file_path, item.line_start, item.line_end, item.role)
        if key not in seen:
            seen.add(key)
            deduped.append(item)
    return deduped


def detect_unit_mismatches(model: ProjectModel) -> list[CandidateFinding]:
    """Compare producer-emitted vs consumer-assumed units across all event links."""
    findings: list[CandidateFinding] = []

    for link in model.event_links:
        for field_cmp in link.shared_fields:
            comparison = evaluate_unit_pair(
                field_cmp.producer_unit,
                field_cmp.consumer_unit,
            )
            if comparison is None or not comparison.is_mismatch:
                continue

            evidence = _collect_link_evidence(
                link,
                field_cmp.producer_signals,
                field_cmp.consumer_signals,
            )
            if not evidence:
                continue

            event_name = (
                link.producer_event or link.consumer_event or link.topic
            )
            category = "UNIT_MISMATCH"
            finding_id = _stable_finding_id(
                model.project_id,
                category,
                link.topic,
                link.producer_service,
                link.consumer_service,
                field_cmp.field_name,
            )
            title = (
                f"Unit mismatch on '{event_name}.{field_cmp.field_name}': "
                f"{link.producer_service} emits {comparison.producer_unit}, "
                f"{link.consumer_service} expects {comparison.consumer_unit}"
            )
            summary = (
                f"Across Kafka topic '{link.topic}', {link.producer_service} produces "
                f"field '{field_cmp.field_name}' in '{comparison.producer_unit}', while "
                f"{link.consumer_service} consumes it assuming '{comparison.consumer_unit}'. "
                f"{comparison.reason}"
            )

            findings.append(
                CandidateFinding(
                    id=finding_id,
                    project_id=model.project_id,
                    status="CANDIDATE",
                    category=category,
                    severity=comparison.severity,
                    services=[link.producer_service, link.consumer_service],
                    event=event_name,
                    topic=link.topic,
                    field=field_cmp.field_name,
                    producer_unit=comparison.producer_unit,
                    consumer_unit=comparison.consumer_unit,
                    scale_factor=comparison.scale_factor,
                    title=title,
                    summary=summary,
                    evidence=evidence,
                )
            )

    return findings
