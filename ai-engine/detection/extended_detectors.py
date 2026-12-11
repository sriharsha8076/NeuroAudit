"""Deterministic semantic detectors for S13b..S13g."""

from __future__ import annotations

from detection.common import dedupe_evidence, span_to_evidence, stable_finding_id
from detection.models import CandidateFinding, FindingEvidence
from project_intelligence.models import EventLinkInfo, ProjectModel
from semantic_rules.semantic_detectors_rules import (
    evaluate_idempotency,
    evaluate_ordering_rule,
    evaluate_refund_invariant,
    evaluate_relationship_usage,
    evaluate_state_transition,
    evaluate_timezone_pair,
)


def _link_service_map(model: ProjectModel) -> dict[str, EventLinkInfo]:
    return {link.topic: link for link in model.event_links}


def detect_timezone_mismatches(model: ProjectModel) -> list[CandidateFinding]:
    """S13b: Detect timestamp/timezone mismatches across service event boundaries."""
    findings: list[CandidateFinding] = []
    for link in model.timezone_links:
        cmp = evaluate_timezone_pair(link.producer_timezone, link.consumer_timezone)
        if cmp is None:
            continue

        raw_ev: list[FindingEvidence] = [
            span_to_evidence(
                sig.evidence,
                link.producer_service,
                "producer",
                sig.source_kind,
                sig.detail,
            )
            for sig in link.producer_signals
        ]
        raw_ev.extend(
            span_to_evidence(
                sig.evidence,
                link.consumer_service,
                "consumer",
                sig.source_kind,
                sig.detail,
            )
            for sig in link.consumer_signals
        )
        evidence = dedupe_evidence(raw_ev)
        if not evidence:
            continue

        category = "TIMEZONE_MISMATCH"
        findings.append(
            CandidateFinding(
                id=stable_finding_id(
                    model.project_id,
                    category,
                    link.topic,
                    link.producer_service,
                    link.consumer_service,
                    link.field_name,
                ),
                project_id=model.project_id,
                status="CANDIDATE",
                category=category,
                severity=cmp.severity,
                services=[link.producer_service, link.consumer_service],
                event=link.event_name,
                topic=link.topic,
                field=link.field_name,
                producer_unit=cmp.producer_timezone,
                consumer_unit=cmp.consumer_timezone,
                scale_factor=None,
                title=(
                    f"Timezone mismatch on {link.event_name}.{link.field_name} "
                    f"({cmp.producer_timezone} vs {cmp.consumer_timezone})"
                ),
                summary=cmp.reason,
                evidence=evidence,
            )
        )
    return findings


def detect_state_transition_mismatches(model: ProjectModel) -> list[CandidateFinding]:
    """S13c: Detect invalid or unguarded lifecycle transitions against extracted state machines."""
    if not model.state_machines or not model.observed_transitions:
        return []

    combined_allowed: dict[str, list[str]] = {}
    all_states: set[str] = set()
    machine_evidence: list[FindingEvidence] = []
    for sm in model.state_machines:
        # Prefer richer code-defined transition map when both code and doc exist.
        all_states.update(sm.states)
        for src, dsts in sm.allowed_transitions.items():
            existing = combined_allowed.setdefault(src, [])
            for d in dsts:
                if d not in existing:
                    existing.append(d)
        machine_evidence.append(
            span_to_evidence(
                sm.evidence,
                sm.service,
                "contract",
                "state_machine",
                f"State machine {sm.name}: {sm.allowed_transitions}",
            )
        )

    links_by_topic = _link_service_map(model)
    findings: list[CandidateFinding] = []
    seen_ids: set[str] = set()

    for tr in model.observed_transitions:
        violation = evaluate_state_transition(
            tr.from_state,
            tr.to_state,
            combined_allowed,
            all_states,
            tr.validated,
        )
        if violation is None:
            continue

        topic = tr.topic or f"{tr.class_name}.{tr.method_name}"
        event_name = tr.event_name or tr.class_name
        link = links_by_topic.get(tr.topic or "")
        services = (
            [link.producer_service, link.consumer_service]
            if link
            else [tr.service]
        )

        ev_items: list[FindingEvidence] = [
            span_to_evidence(
                tr.evidence,
                tr.service,
                "consumer",
                "state_transition",
                tr.evidence.detail or f"{tr.class_name}.{tr.method_name}",
            )
        ]
        if link:
            for lev in link.evidence:
                if lev.file_path:
                    role = "producer" if link.producer_service in lev.file_path else "contract"
                    svc = link.producer_service if role == "producer" else link.consumer_service
                    ev_items.append(
                        span_to_evidence(lev, svc, role, "producer_status", lev.detail)
                    )
        ev_items.extend(machine_evidence)
        evidence = dedupe_evidence(ev_items)

        category = "STATE_TRANSITION_MISMATCH"
        fid = stable_finding_id(
            model.project_id,
            category,
            topic,
            services[0],
            services[-1],
            "status",
        )
        if fid in seen_ids:
            continue
        seen_ids.add(fid)

        findings.append(
            CandidateFinding(
                id=fid,
                project_id=model.project_id,
                status="CANDIDATE",
                category=category,
                severity=violation.severity,
                services=services,
                event=event_name,
                topic=topic,
                field="status",
                producer_unit=violation.from_state,
                consumer_unit=violation.to_state,
                scale_factor=None,
                title=(
                    f"Illegal state transition on {event_name} "
                    f"({violation.from_state} -> {violation.to_state})"
                ),
                summary=violation.reason,
                evidence=evidence,
            )
        )
    return findings


def detect_event_ordering_violations(model: ProjectModel) -> list[CandidateFinding]:
    """S13d: Detect lifecycle event sequence inversions or missing consumer ordering guards."""
    if not model.event_ordering_rules:
        return []

    links_by_topic = _link_service_map(model)
    em_by_topic = {e.topic: e for e in model.observed_event_emissions}
    chk_by_topic = {c.topic: c for c in model.consumer_ordering_checks}

    findings: list[CandidateFinding] = []
    seen_ids: set[str] = set()

    for rule in model.event_ordering_rules:
        violations = evaluate_ordering_rule(
            rule,
            model.observed_event_emissions,
            model.consumer_ordering_checks,
        )
        for v in violations:
            link = links_by_topic.get(v.topic)
            em = em_by_topic.get(v.topic)
            chk = chk_by_topic.get(v.topic)
            prod_svc = link.producer_service if link else (em.service if em else "producer")
            cons_svc = link.consumer_service if link else (chk.service if chk else "consumer")
            services = [prod_svc] if prod_svc == cons_svc else [prod_svc, cons_svc]

            ev_items: list[FindingEvidence] = [
                span_to_evidence(
                    rule.evidence,
                    prod_svc,
                    "contract",
                    "domain_rule",
                    f"Documented ordering rule in {rule.source_file}",
                )
            ]
            if em:
                ev_items.append(
                    span_to_evidence(em.evidence, prod_svc, "producer", "emission", em.evidence.detail)
                )
            if chk:
                ev_items.append(
                    span_to_evidence(chk.evidence, cons_svc, "consumer", "ordering_guard", chk.evidence.detail)
                )
            evidence = dedupe_evidence(ev_items)

            category = "EVENT_ORDERING_VIOLATION"
            fid = stable_finding_id(
                model.project_id,
                category,
                v.topic,
                prod_svc,
                cons_svc,
                v.field_name,
            )
            if fid in seen_ids:
                continue
            seen_ids.add(fid)

            findings.append(
                CandidateFinding(
                    id=fid,
                    project_id=model.project_id,
                    status="CANDIDATE",
                    category=category,
                    severity=v.severity,
                    services=services,
                    event=v.event_name,
                    topic=v.topic,
                    field=v.field_name,
                    producer_unit=v.producer_expectation,
                    consumer_unit=v.consumer_behavior,
                    scale_factor=None,
                    title=f"Event ordering violation on topic {v.topic}",
                    summary=v.reason,
                    evidence=evidence,
                )
            )
    return findings


def detect_idempotency_gaps(model: ProjectModel) -> list[CandidateFinding]:
    """S13e: Detect mutating financial consumers missing deduplication/idempotency checks."""
    findings: list[CandidateFinding] = []
    for link in model.idempotency_links:
        violation = evaluate_idempotency(link)
        if violation is None:
            continue

        ev_items: list[FindingEvidence] = [
            span_to_evidence(
                link.consumer_evidence,
                link.consumer_service,
                "consumer",
                "idempotency_check",
                f"Consumer {link.consumer_service} lacks deduplication guard for {link.topic}",
            )
        ]
        if link.producer_evidence:
            ev_items.append(
                span_to_evidence(
                    link.producer_evidence,
                    link.producer_service,
                    "producer",
                    "idempotency_key",
                    f"Producer emits idempotency key '{link.producer_idempotency_field}'",
                )
            )
        evidence = dedupe_evidence(ev_items)

        category = "IDEMPOTENCY_MISSING"
        key_field = link.producer_idempotency_field or "eventId"
        findings.append(
            CandidateFinding(
                id=stable_finding_id(
                    model.project_id,
                    category,
                    link.topic,
                    link.producer_service,
                    link.consumer_service,
                    key_field,
                ),
                project_id=model.project_id,
                status="CANDIDATE",
                category=category,
                severity=violation.severity,
                services=[link.producer_service, link.consumer_service],
                event=link.event_type or link.topic,
                topic=link.topic,
                field=key_field,
                producer_unit=f"key:{key_field}",
                consumer_unit="no-dedup-guard",
                scale_factor=None,
                title=f"Missing idempotency guard on {link.consumer_service} ({link.topic})",
                summary=violation.reason,
                evidence=evidence,
            )
        )
    return findings


def detect_relationship_mismatches(model: ProjectModel) -> list[CandidateFinding]:
    """S13f: Detect mismatched foreign-key / correlation identifiers (`stationId` vs `sessionId`)."""
    findings: list[CandidateFinding] = []
    seen_ids: set[str] = set()
    prod_topic_by_event = {
        (p.service, p.event_type): p.topic for p in model.kafka_producers if p.event_type
    }

    for usage in model.relationship_usages:
        violation = evaluate_relationship_usage(usage)
        if violation is None:
            continue

        topic = prod_topic_by_event.get((usage.service, usage.target_type), f"{usage.target_type}.{usage.method_name}")
        link = _link_service_map(model).get(topic)
        services = (
            [link.producer_service, link.consumer_service]
            if link
            else [usage.service]
        )

        ev_items: list[FindingEvidence] = [
            span_to_evidence(
                usage.evidence,
                usage.service,
                "producer",
                "relationship_call",
                f"{usage.target_type}.{usage.target_field} bound to {usage.passed_expression}",
            )
        ]
        if usage.schema_evidence:
            ev_items.append(
                span_to_evidence(
                    usage.schema_evidence,
                    usage.service,
                    "contract",
                    "schema_field",
                    f"Target field {usage.target_type}.{usage.target_field}",
                )
            )
        evidence = dedupe_evidence(ev_items)

        category = "RELATIONSHIP_MISMATCH"
        fid = stable_finding_id(
            model.project_id,
            category,
            topic,
            usage.service,
            usage.target_type,
            usage.target_field,
        )
        if fid in seen_ids:
            continue
        seen_ids.add(fid)

        findings.append(
            CandidateFinding(
                id=fid,
                project_id=model.project_id,
                status="CANDIDATE",
                category=category,
                severity=violation.severity,
                services=services,
                event=usage.target_type,
                topic=topic,
                field=usage.target_field,
                producer_unit=usage.inferred_source_field or "unknown",
                consumer_unit=usage.target_field,
                scale_factor=None,
                title=(
                    f"Entity relationship mismatch: '{usage.inferred_source_field}' passed to "
                    f"{usage.target_type}.{usage.target_field}"
                ),
                summary=violation.reason,
                evidence=evidence,
            )
        )
    return findings


def detect_invariant_violations(model: ProjectModel) -> list[CandidateFinding]:
    """S13g: Detect missing business-invariant enforcement (e.g., cumulative refund <= captured)."""
    if not model.invariant_rules or not model.invariant_checks:
        return []

    links_by_topic = _link_service_map(model)
    findings: list[CandidateFinding] = []
    seen_ids: set[str] = set()

    for check in model.invariant_checks:
        violation = evaluate_refund_invariant(check, model.invariant_rules)
        if violation is None:
            continue

        topic = check.topic or f"{check.class_name}.{check.method_name}"
        link = links_by_topic.get(check.topic or "")
        services = (
            [link.producer_service, link.consumer_service]
            if link
            else [check.service]
        )

        ev_items: list[FindingEvidence] = [
            span_to_evidence(
                check.evidence,
                check.service,
                "consumer",
                "invariant_check",
                check.guard_detail,
            )
        ]
        for rule in model.invariant_rules:
            ev_items.append(
                span_to_evidence(
                    rule.evidence,
                    rule.service or check.service,
                    "contract",
                    "invariant_rule",
                    f"Invariant {rule.name}: {rule.lhs_field} {rule.operator} {rule.rhs_field}",
                )
            )
        evidence = dedupe_evidence(ev_items)

        category = "INVARIANT_VIOLATION"
        fid = stable_finding_id(
            model.project_id,
            category,
            topic,
            services[0],
            check.service,
            "refundAmount",
        )
        if fid in seen_ids:
            continue
        seen_ids.add(fid)

        findings.append(
            CandidateFinding(
                id=fid,
                project_id=model.project_id,
                status="CANDIDATE",
                category=category,
                severity=violation.severity,
                services=services,
                event=(link.consumer_event if link else None) or topic,
                topic=topic,
                field="refundAmount",
                producer_unit="refund <= captured required",
                consumer_unit="unguarded refund sum",
                scale_factor=None,
                title=f"Business invariant violation in {check.service}.{check.method_name} (refund <= captured)",
                summary=violation.reason,
                evidence=evidence,
            )
        )
    return findings


def detect_all_extended_semantics(model: ProjectModel) -> list[CandidateFinding]:
    """Run all S13b..S13g deterministic semantic detectors over a ProjectModel."""
    return [
        *detect_timezone_mismatches(model),
        *detect_state_transition_mismatches(model),
        *detect_event_ordering_violations(model),
        *detect_idempotency_gaps(model),
        *detect_relationship_mismatches(model),
        *detect_invariant_violations(model),
    ]
