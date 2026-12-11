"""Deterministic cross-service unit-mismatch detector."""

from __future__ import annotations

from detection.common import dedupe_evidence, span_to_evidence, stable_finding_id
from detection.models import CandidateFinding, FindingEvidence
from project_intelligence.models import EventLinkInfo, ProjectModel, UnitSignal
from semantic_rules.unit_rules import evaluate_unit_pair


def _collect_link_evidence(
    link: EventLinkInfo,
    producer_signals: list[UnitSignal],
    consumer_signals: list[UnitSignal],
) -> list[FindingEvidence]:
    raw_items: list[FindingEvidence] = []

    for sig in producer_signals:
        raw_items.append(span_to_evidence(sig.evidence, link.producer_service, "producer", sig.source_kind, sig.detail))
    for sig in consumer_signals:
        raw_items.append(span_to_evidence(sig.evidence, link.consumer_service, "consumer", sig.source_kind, sig.detail))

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
                span_to_evidence(
                    ev,
                    svc,
                    role,  # type: ignore[arg-type]
                    "event_link",
                    ev.detail or f"Topic link {link.topic}",
                )
            )

    return dedupe_evidence(raw_items)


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
            is_currency = comparison.category == "currency"
            category = "CURRENCY_MISMATCH" if is_currency else "UNIT_MISMATCH"
            finding_id = stable_finding_id(
                model.project_id,
                category,
                link.topic,
                link.producer_service,
                link.consumer_service,
                field_cmp.field_name,
            )
            label = "Currency unit mismatch" if is_currency else "Unit mismatch"
            title = (
                f"{label} on '{event_name}.{field_cmp.field_name}': "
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
