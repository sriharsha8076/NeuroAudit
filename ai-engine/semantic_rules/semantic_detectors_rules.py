"""Pure deterministic semantic rules for S13b..S13g detectors."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from project_intelligence.models import (
    BusinessInvariantRuleInfo,
    ConsumerOrderingCheckInfo,
    EventOrderingRuleInfo,
    IdempotencyLinkInfo,
    ObservedEventEmissionInfo,
    ObservedInvariantCheckInfo,
    RelationshipUsageInfo,
)
from project_intelligence.units import normalize_timezone


@dataclass(frozen=True)
class TimezoneComparison:
    """Result of comparing producer vs consumer timezone assumptions."""

    producer_timezone: str
    consumer_timezone: str
    severity: Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"]
    reason: str


def evaluate_timezone_pair(
    producer_tz_raw: str | None,
    consumer_tz_raw: str | None,
) -> TimezoneComparison | None:
    """Return a TimezoneComparison mismatch if canonical timezones differ."""
    p_tz = normalize_timezone(producer_tz_raw) or (producer_tz_raw.strip() if producer_tz_raw else None)
    c_tz = normalize_timezone(consumer_tz_raw) or (consumer_tz_raw.strip() if consumer_tz_raw else None)
    if not p_tz or not c_tz or p_tz == c_tz:
        return None
    return TimezoneComparison(
        producer_timezone=p_tz,
        consumer_timezone=c_tz,
        severity="HIGH",
        reason=(
            f"Producer emits timestamps in '{p_tz}' while consumer parses/interprets "
            f"them in '{c_tz}' without timezone alignment."
        ),
    )


@dataclass(frozen=True)
class StateTransitionViolation:
    """Result when an observed state transition violates the state machine."""

    from_state: str
    to_state: str
    allowed_targets: list[str]
    severity: Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"]
    reason: str


def evaluate_state_transition(
    from_state: str | None,
    to_state: str,
    allowed_transitions: dict[str, list[str]],
    all_states: set[str],
    validated: bool,
) -> StateTransitionViolation | None:
    """Check whether `(from_state -> to_state)` violates `allowed_transitions`."""
    if not from_state or to_state not in all_states:
        return None
    if from_state not in all_states:
        return None

    allowed = allowed_transitions.get(from_state, [])
    if to_state not in allowed:
        allowed_desc = ", ".join(allowed) if allowed else "<terminal state: none>"
        return StateTransitionViolation(
            from_state=from_state,
            to_state=to_state,
            allowed_targets=list(allowed),
            severity="CRITICAL",
            reason=(
                f"Illegal state transition '{from_state} -> {to_state}'; "
                f"allowed transitions from '{from_state}': {allowed_desc}."
            ),
        )
    if not validated:
        return StateTransitionViolation(
            from_state=from_state,
            to_state=to_state,
            allowed_targets=list(allowed),
            severity="HIGH",
            reason=f"Unguarded state transition '{from_state} -> {to_state}' bypasses state validation.",
        )
    return None


@dataclass(frozen=True)
class OrderingViolation:
    """Result when producer sequences or consumer checks violate documented topic order."""

    topic: str
    event_name: str
    field_name: str
    producer_expectation: str
    consumer_behavior: str
    severity: Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"]
    reason: str


def evaluate_ordering_rule(
    rule: EventOrderingRuleInfo,
    emissions: list[ObservedEventEmissionInfo],
    consumer_checks: list[ConsumerOrderingCheckInfo],
) -> list[OrderingViolation]:
    """Validate producer sequence monotonicity and consumer ordering guards for a topic chain."""
    violations: list[OrderingViolation] = []
    emitted_by_topic: dict[str, ObservedEventEmissionInfo] = {
        e.topic: e for e in emissions
    }
    check_by_topic: dict[str, ConsumerOrderingCheckInfo] = {
        c.topic: c for c in consumer_checks
    }

    sequenced_topics: list[tuple[int, str, ObservedEventEmissionInfo]] = []
    for idx, topic in enumerate(rule.ordered_topics):
        em = emitted_by_topic.get(topic)
        if em is not None and em.sequence_number is not None:
            sequenced_topics.append((idx, topic, em))

    # 1. Check producer sequence monotonicity along documented chain order.
    for pos in range(1, len(sequenced_topics)):
        _prev_idx, prev_topic, prev_em = sequenced_topics[pos - 1]
        _curr_idx, curr_topic, curr_em = sequenced_topics[pos]
        if (
            prev_em.sequence_number is not None
            and curr_em.sequence_number is not None
            and curr_em.sequence_number <= prev_em.sequence_number
        ):
            violations.append(
                OrderingViolation(
                    topic=curr_topic,
                    event_name=curr_em.event_type or curr_topic,
                    field_name="sequenceNumber",
                    producer_expectation=f"{prev_topic}:seq={prev_em.sequence_number} < {curr_topic}:seq={curr_em.sequence_number}",
                    consumer_behavior=f"{curr_topic} emitted with seq={curr_em.sequence_number}",
                    severity="HIGH",
                    reason=(
                        f"Lifecycle ordering violation: '{curr_topic}' follows '{prev_topic}' "
                        f"in domain rules, but producer emits sequenceNumber={curr_em.sequence_number} "
                        f"(not greater than {prev_em.sequence_number})."
                    ),
                )
            )

    # 2. Check downstream consumers with prior prerequisite steps enforce prior-record + sequence guards.
    for pos in range(1, len(sequenced_topics)):
        _idx, topic, em = sequenced_topics[pos]
        chk = check_by_topic.get(topic)
        if chk is None:
            continue
        if not chk.checks_prior_record or not chk.checks_sequence:
            missing = []
            if not chk.checks_prior_record:
                missing.append("prior-record existence check")
            if not chk.checks_sequence:
                missing.append("monotonic sequenceNumber guard")
            violations.append(
                OrderingViolation(
                    topic=topic,
                    event_name=em.event_type or topic,
                    field_name="sequenceNumber",
                    producer_expectation="monotonic sequenceNumber after prerequisite capture event",
                    consumer_behavior=f"missing {' and '.join(missing)}",
                    severity="HIGH",
                    reason=(
                        f"Consumer for follow-up event '{topic}' is missing "
                        f"{' and '.join(missing)} required to reject out-of-order delivery."
                    ),
                )
            )

    return violations


@dataclass(frozen=True)
class IdempotencyViolation:
    """Result when a financial mutating Kafka consumer lacks deduplication."""

    severity: Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"]
    reason: str


def evaluate_idempotency(link: IdempotencyLinkInfo) -> IdempotencyViolation | None:
    """Flag financial event consumers that omit idempotent deduplication."""
    if not link.is_mutating_financial:
        return None
    if link.consumer_has_dedup_guard:
        return None
    key_desc = link.producer_idempotency_field or "eventId/idempotencyKey"
    return IdempotencyViolation(
        severity="HIGH",
        reason=(
            f"Producer supplies idempotency identifier '{key_desc}' on financial topic '{link.topic}', "
            f"but consumer '{link.consumer_service}' performs no deduplication check before mutating state."
        ),
    )


@dataclass(frozen=True)
class RelationshipViolation:
    """Result when a foreign-key / correlation ID field receives a mismatched identifier."""

    severity: Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"]
    reason: str


def evaluate_relationship_usage(usage: RelationshipUsageInfo) -> RelationshipViolation | None:
    """Detect mismatched `*Id` field bindings (e.g. stationId passed to sessionId)."""
    src = usage.inferred_source_field
    dst = usage.target_field
    if not src or not dst.endswith("Id") or not src.endswith("Id"):
        return None
    if src == dst:
        return None
    return RelationshipViolation(
        severity="HIGH",
        reason=(
            f"Entity relationship mismatch in {usage.class_name}.{usage.method_name}: "
            f"'{usage.target_type}.{dst}' is populated from '{usage.passed_expression}' "
            f"(inferred '{src}') instead of '{dst}'."
        ),
    )


@dataclass(frozen=True)
class InvariantViolation:
    """Result when a consumer method violates a documented/SQL business invariant."""

    rule_name: str
    severity: Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"]
    reason: str


def evaluate_refund_invariant(
    check: ObservedInvariantCheckInfo,
    rules: list[BusinessInvariantRuleInfo],
) -> InvariantViolation | None:
    """Flag missing `refund <= captured` invariant guard when domain/SQL rules declare it."""
    if check.domain_kind != "refund_within_captured":
        return None
    if not rules or check.has_refund_captured_guard:
        return None
    return InvariantViolation(
        rule_name=rules[0].name,
        severity="CRITICAL",
        reason=(
            f"Business invariant violation in {check.service} ({check.class_name}.{check.method_name}): "
            f"refund processing does not verify cumulative refundAmount <= capturedAmount "
            f"declared in {rules[0].source_file}."
        ),
    )
