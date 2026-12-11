"""Positive and negative tests for S13a..S13g deterministic semantic detectors."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from detection import (
    detect_event_ordering_violations,
    detect_idempotency_gaps,
    detect_invariant_violations,
    detect_relationship_mismatches,
    detect_state_transition_mismatches,
    detect_timezone_mismatches,
    detect_unit_mismatches,
    run_deterministic_detection,
)
from ingestion.ingestor import ingest_zip_bytes
from main import app
from project_intelligence import EvidenceSpan, ProjectModel, extract_project_model
from project_intelligence.models import (
    BusinessInvariantRuleInfo,
    ConsumerOrderingCheckInfo,
    EventOrderingRuleInfo,
    IdempotencyLinkInfo,
    ObservedEventEmissionInfo,
    ObservedInvariantCheckInfo,
    RelationshipUsageInfo,
)
from semantic_rules import (
    evaluate_idempotency,
    evaluate_ordering_rule,
    evaluate_refund_invariant,
    evaluate_relationship_usage,
    evaluate_state_transition,
    evaluate_timezone_pair,
    evaluate_unit_pair,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def _archive_branch_zip(branch: str) -> bytes:
    proc = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "archive", "--format=zip", f"{branch}:demo/chargesphere"],
        capture_output=True,
        check=True,
    )
    return proc.stdout


def _model_for_branch(branch: str, project_id: str) -> ProjectModel:
    zip_bytes = _archive_branch_zip(branch)
    inventory = ingest_zip_bytes(zip_bytes, source_name=f"{project_id}.zip", project_id=project_id)
    return extract_project_model(inventory)


def _assert_grounded_candidate(finding) -> None:
    assert finding.status == "CANDIDATE"
    assert len(finding.evidence) >= 1
    for ev in finding.evidence:
        assert ev.file_path
        assert 1 <= ev.line_start <= ev.line_end


def test_clean_main_extended_chargesphere_is_silent_across_all_s13_detectors() -> None:
    """Negative integration check: clean main produces zero findings across S13a..S13g."""
    model = _model_for_branch("main", "s13-clean-main")
    result = run_deterministic_detection(model)
    assert result.findings == []
    assert detect_unit_mismatches(model) == []
    assert detect_timezone_mismatches(model) == []
    assert detect_state_transition_mismatches(model) == []
    assert detect_event_ordering_violations(model) == []
    assert detect_idempotency_gaps(model) == []
    assert detect_relationship_mismatches(model) == []
    assert detect_invariant_violations(model) == []


def test_s13a_currency_mismatch_positive_and_negative() -> None:
    """S13a: Detects paise vs rupees on bug/currency-mismatch; silent when units align."""
    model = _model_for_branch("bug/currency-mismatch", "s13a-pos")
    findings = detect_unit_mismatches(model)
    currency_findings = [f for f in findings if f.category == "CURRENCY_MISMATCH"]
    assert len(currency_findings) >= 1
    cap = next(f for f in currency_findings if f.topic == "payment.captured")
    _assert_grounded_candidate(cap)
    assert cap.severity == "CRITICAL"
    assert cap.services == ["billing-service", "settlement-service"]
    assert cap.field == "amount"
    assert cap.producer_unit == "paise"
    assert cap.consumer_unit == "rupees"
    assert cap.scale_factor == 100.0
    assert any("PaymentEventProducer.java" in ev.file_path for ev in cap.evidence)
    assert any("SettlementService.java" in ev.file_path for ev in cap.evidence)

    # Negative check: compatible / identical currency units produce no mismatch.
    assert evaluate_unit_pair("paise", "paise") is None
    assert evaluate_unit_pair("INR", "rupees") is None


def test_s13b_timezone_mismatch_positive_and_negative() -> None:
    """S13b: Detects IST vs UTC on bug/timezone-mismatch; silent when timezones align."""
    model = _model_for_branch("bug/timezone-mismatch", "s13b-pos")
    findings = detect_timezone_mismatches(model)
    assert len(findings) == 1
    f = findings[0]
    _assert_grounded_candidate(f)
    assert f.category == "TIMEZONE_MISMATCH"
    assert f.severity == "HIGH"
    assert f.topic == "payment.captured"
    assert f.field == "capturedAt"
    assert f.producer_unit == "IST"
    assert f.consumer_unit == "UTC"
    assert any("PaymentEventProducer.java" in ev.file_path for ev in f.evidence)
    assert any("SettlementService.java" in ev.file_path for ev in f.evidence)

    # Negative check: equivalent UTC aliases do not trigger.
    assert evaluate_timezone_pair("UTC", "GMT") is None
    assert evaluate_timezone_pair("UTC", None) is None


def test_s13c_state_transition_mismatch_positive_and_negative() -> None:
    """S13c: Detects illegal INITIATED -> SETTLED transition on bug/state-transition."""
    model = _model_for_branch("bug/state-transition", "s13c-pos")
    findings = detect_state_transition_mismatches(model)
    assert len(findings) >= 1
    f = next(item for item in findings if item.topic == "payment.captured")
    _assert_grounded_candidate(f)
    assert f.category == "STATE_TRANSITION_MISMATCH"
    assert f.severity == "CRITICAL"
    assert f.producer_unit == "INITIATED"
    assert f.consumer_unit == "SETTLED"
    assert any("SettlementService.java" in ev.file_path for ev in f.evidence)

    # Negative check: legal validated transition CAPTURED -> SETTLED is silent.
    allowed = {"AUTHORIZED": ["CAPTURED"], "CAPTURED": ["SETTLED"], "SETTLED": ["REFUNDED"]}
    assert evaluate_state_transition("CAPTURED", "SETTLED", allowed, set(allowed.keys()), True) is None


def test_s13d_event_ordering_violation_positive_and_negative() -> None:
    """S13d: Detects inverted sequenceNumber / dropped ordering guard on bug/event-ordering."""
    model = _model_for_branch("bug/event-ordering", "s13d-pos")
    findings = detect_event_ordering_violations(model)
    assert len(findings) >= 1
    f = findings[0]
    _assert_grounded_candidate(f)
    assert f.category == "EVENT_ORDERING_VIOLATION"
    assert f.topic == "payment.refund.requested"
    assert f.field == "sequenceNumber"
    assert any("domain-rules.md" in ev.file_path for ev in f.evidence)
    assert any("PaymentEventProducer.java" in ev.file_path for ev in f.evidence)

    # Negative check: strictly increasing emission sequences + guarded consumer are silent.
    span = EvidenceSpan(file_path="doc.md", line_start=1, line_end=1)
    rule = EventOrderingRuleInfo(
        ordered_topics=["payment.captured", "payment.refund.requested"],
        source_file="doc.md",
        evidence=span,
    )
    emissions = [
        ObservedEventEmissionInfo(
            service="billing-service", class_name="P", method_name="m1",
            topic="payment.captured", sequence_number=1, evidence=span,
        ),
        ObservedEventEmissionInfo(
            service="billing-service", class_name="P", method_name="m2",
            topic="payment.refund.requested", sequence_number=2, evidence=span,
        ),
    ]
    checks = [
        ConsumerOrderingCheckInfo(
            service="settlement-service", topic="payment.refund.requested",
            checks_prior_record=True, checks_sequence=True, evidence=span,
        )
    ]
    assert evaluate_ordering_rule(rule, emissions, checks) == []


def test_s13e_idempotency_missing_positive_and_negative() -> None:
    """S13e: Detects missing deduplication guard on bug/duplicate-idempotency."""
    model = _model_for_branch("bug/duplicate-idempotency", "s13e-pos")
    findings = detect_idempotency_gaps(model)
    assert len(findings) >= 1
    f = next(item for item in findings if item.topic == "payment.captured")
    _assert_grounded_candidate(f)
    assert f.category == "IDEMPOTENCY_MISSING"
    assert f.severity == "HIGH"
    assert f.field == "eventId"
    assert any("SettlementService.java" in ev.file_path for ev in f.evidence)

    # Negative check: guarded financial consumer or non-financial consumer is silent.
    span = EvidenceSpan(file_path="Svc.java", line_start=1, line_end=5)
    guarded = IdempotencyLinkInfo(
        topic="payment.captured",
        producer_service="billing-service",
        consumer_service="settlement-service",
        producer_idempotency_field="eventId",
        consumer_has_dedup_guard=True,
        is_mutating_financial=True,
        consumer_evidence=span,
    )
    non_financial = IdempotencyLinkInfo(
        topic="telemetry.ping",
        producer_service="a",
        consumer_service="b",
        producer_idempotency_field="eventId",
        consumer_has_dedup_guard=False,
        is_mutating_financial=False,
        consumer_evidence=span,
    )
    assert evaluate_idempotency(guarded) is None
    assert evaluate_idempotency(non_financial) is None


def test_s13f_relationship_mismatch_positive_and_negative() -> None:
    """S13f: Detects stationId passed into sessionId on bug/relationship-mismatch."""
    model = _model_for_branch("bug/relationship-mismatch", "s13f-pos")
    findings = detect_relationship_mismatches(model)
    assert len(findings) == 1
    f = findings[0]
    _assert_grounded_candidate(f)
    assert f.category == "RELATIONSHIP_MISMATCH"
    assert f.severity == "HIGH"
    assert f.topic == "payment.captured"
    assert f.field == "sessionId"
    assert f.producer_unit == "stationId"
    assert f.consumer_unit == "sessionId"
    assert any("PaymentEventProducer.java" in ev.file_path for ev in f.evidence)

    # Negative check: matching identifier binding produces no violation.
    span = EvidenceSpan(file_path="P.java", line_start=10, line_end=15)
    ok_usage = RelationshipUsageInfo(
        service="billing-service",
        class_name="PaymentEventProducer",
        method_name="publishPaymentCaptured",
        target_type="PaymentCapturedEvent",
        target_field="sessionId",
        passed_expression="record.sessionId()",
        inferred_source_field="sessionId",
        evidence=span,
    )
    assert evaluate_relationship_usage(ok_usage) is None


def test_s13g_business_invariant_violation_positive_and_negative() -> None:
    """S13g: Detects omitted refund <= captured invariant check on bug/business-invariant."""
    model = _model_for_branch("bug/business-invariant", "s13g-pos")
    findings = detect_invariant_violations(model)
    assert len(findings) == 1
    f = findings[0]
    _assert_grounded_candidate(f)
    assert f.category == "INVARIANT_VIOLATION"
    assert f.severity == "CRITICAL"
    assert f.topic == "payment.refund.requested"
    assert f.field == "refundAmount"
    assert any("SettlementService.java" in ev.file_path for ev in f.evidence)
    assert any("domain-rules.md" in ev.file_path or "schema.sql" in ev.file_path for ev in f.evidence)

    # Negative check: guarded refund handler is silent.
    span = EvidenceSpan(file_path="SettlementService.java", line_start=80, line_end=115)
    rules = [
        BusinessInvariantRuleInfo(
            name="refund_within_captured",
            lhs_field="refundAmount",
            operator="<=",
            rhs_field="capturedAmount",
            source_file="docs/domain-rules.md",
            evidence=span,
        )
    ]
    ok_check = ObservedInvariantCheckInfo(
        service="settlement-service",
        class_name="SettlementService",
        method_name="processRefundRequested",
        topic="payment.refund.requested",
        domain_kind="refund_within_captured",
        has_refund_captured_guard=True,
        guard_detail="Enforces invariant: nextRefundTotal.compareTo(capturedAmount) > 0",
        evidence=span,
    )
    assert evaluate_refund_invariant(ok_check, rules) is None


@pytest.mark.parametrize(
    ("branch", "expected_category"),
    [
        ("bug/currency-mismatch", "CURRENCY_MISMATCH"),
        ("bug/timezone-mismatch", "TIMEZONE_MISMATCH"),
        ("bug/state-transition", "STATE_TRANSITION_MISMATCH"),
        ("bug/event-ordering", "EVENT_ORDERING_VIOLATION"),
        ("bug/duplicate-idempotency", "IDEMPOTENCY_MISSING"),
        ("bug/relationship-mismatch", "RELATIONSHIP_MISMATCH"),
        ("bug/business-invariant", "INVARIANT_VIOLATION"),
    ],
)
def test_detect_zip_endpoint_reports_s13_categories(branch: str, expected_category: str) -> None:
    """End-to-end /detect/zip endpoint detects each S13 bug branch with grounded evidence."""
    zip_bytes = _archive_branch_zip(branch)
    client = TestClient(app)
    resp = client.post(
        "/detect/zip",
        files={"file": (f"{branch.replace('/', '-')}.zip", zip_bytes, "application/zip")},
        data={"project_id": f"api-{expected_category.lower()}"},
    )
    assert resp.status_code == 200
    body = resp.json()
    categories = [f["category"] for f in body["findings"]]
    assert expected_category in categories
    for f in body["findings"]:
        if f["category"] == expected_category:
            assert f["status"] == "CANDIDATE"
            assert len(f["evidence"]) >= 1
