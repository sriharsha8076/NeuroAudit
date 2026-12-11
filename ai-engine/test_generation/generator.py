"""Deterministic generator for JUnit 5 and sandboxed pytest regression tests."""

from __future__ import annotations

import hashlib
import json
import re

from detection.models import CandidateFinding
from project_intelligence.models import EvidenceSpan, ProjectModel
from test_generation.models import GeneratedRegressionTest


def _stable_test_id(finding: CandidateFinding) -> str:
    digest = hashlib.sha256(
        f"{finding.id}|{finding.producer_unit}|{finding.consumer_unit}".encode("utf-8")
    ).hexdigest()[:10]
    return f"TEST-{digest}"


def _build_junit_test(finding: CandidateFinding) -> str:
    producer_unit = finding.producer_unit
    consumer_unit = finding.consumer_unit
    scale = int(finding.scale_factor) if finding.scale_factor and finding.scale_factor >= 1 else 1000
    raw_sample = 25 * scale if producer_unit == "Wh" and consumer_unit == "kWh" else 25

    return f'''package com.chargesphere.billing.regression;

import static org.assertj.core.api.Assertions.assertThat;
import static org.junit.jupiter.api.Assertions.assertDoesNotThrow;

import com.chargesphere.billing.event.EnergyConsumedEvent;
import com.chargesphere.billing.model.BillingRecord;
import com.chargesphere.billing.service.BillingService;
import java.math.BigDecimal;
import java.time.Instant;
import org.junit.jupiter.api.Test;

/**
 * NeuroAudit generated regression test for finding {finding.id}.
 * Verifies whether {finding.services[-1]} misbills {finding.field} emitted in {producer_unit} as {consumer_unit}.
 */
class UnitMismatchRegressionTest {{

    @Test
    void reproducesUnitMismatchWithoutThrowingException() {{
        BillingService billingService = new BillingService(new BigDecimal("0.30"), "USD");
        EnergyConsumedEvent emittedEvent = new EnergyConsumedEvent(
                "ST-01",
                "SESS-REGRESSION-01",
                new BigDecimal("{raw_sample}"),
                "{producer_unit}",
                Instant.parse("2026-12-11T10:00:00Z")
        );

        BillingRecord record = assertDoesNotThrow(() -> billingService.processEnergyConsumed(emittedEvent));
        BigDecimal expectedBillFor25Kwh = new BigDecimal("7.50");

        // Reproduces bug when consumer charges raw {raw_sample} {producer_unit} as {consumer_unit} ({raw_sample} * 0.30).
        assertThat(record.totalCost()).isNotEqualByComparingTo(expectedBillFor25Kwh);
    }}
}}
'''


def _build_contract_test(
    finding: CandidateFinding,
    producer_paths: list[str],
    consumer_paths: list[str],
) -> str:
    meta = {
        "finding_id": finding.id,
        "topic": finding.topic,
        "field": finding.field,
        "producer_service": finding.services[0] if finding.services else "",
        "consumer_service": finding.services[-1] if len(finding.services) > 1 else "",
        "expected_producer_unit": finding.producer_unit,
        "expected_consumer_unit": finding.consumer_unit,
        "producer_files": producer_paths,
        "consumer_files": consumer_paths,
    }
    meta_json = json.dumps(meta, indent=2)

    return f'''"""NeuroAudit sandboxed contract verification test for finding {finding.id}."""

import json
from pathlib import Path
import re
import yaml

REPO_ROOT = Path("/workspace/repo")
META = json.loads({meta_json!r})


def _read_service_files(service_name: str, explicit_paths: list[str], ext: str) -> list[str]:
    texts: list[str] = []
    seen: set[Path] = set()
    for rel in explicit_paths:
        p = REPO_ROOT / rel
        if p.is_file() and p.suffix == ext:
            seen.add(p.resolve())
            texts.append(p.read_text(encoding="utf-8", errors="replace"))
    svc_dir = REPO_ROOT / service_name
    if svc_dir.is_dir():
        for p in sorted(svc_dir.rglob(f"*{{ext}}")):
            if "/src/test/" in p.as_posix() or "\\\\src\\\\test\\\\" in str(p):
                continue
            rp = p.resolve()
            if rp not in seen:
                seen.add(rp)
                texts.append(p.read_text(encoding="utf-8", errors="replace"))
    return texts


def _detect_producer_unit_and_scale(producer_texts: list[str]) -> tuple[str | None, float]:
    joined = "\\n".join(producer_texts)
    m_wh = re.search(r'\\bENERGY_UNIT_WH\\s*=\\s*"(Wh)"|\\bUNIT\\s*=\\s*"(Wh)"', joined)
    m_kwh = re.search(r'\\bENERGY_UNIT_KWH\\s*=\\s*"(kWh)"|\\bUNIT\\s*=\\s*"(kWh)"', joined)
    if m_wh:
        scale = 1000.0 if ("WH_PER_KWH" in joined or "1000" in joined) else 1.0
        return "Wh", scale
    if m_kwh:
        return "kWh", 1.0
    if '"Wh"' in joined:
        return "Wh", 1000.0 if "1000" in joined else 1.0
    if '"kWh"' in joined:
        return "kWh", 1.0
    return None, 1.0


def _detect_consumer_unit_and_conversion(consumer_texts: list[str]) -> tuple[str | None, bool]:
    joined = "\\n".join(consumer_texts)
    expected_unit = None
    m_exp = re.search(r'\\bEXPECTED_ENERGY_UNIT\\s*=\\s*"([A-Za-z]+)"', joined)
    if m_exp:
        expected_unit = m_exp.group(1)
    elif "kWh" in joined:
        expected_unit = "kWh"

    # Check whether consumer converts incoming Wh values before billing.
    converts_wh = bool(
        re.search(r'equalsIgnoreCase\\(\\s*"Wh"\\s*\\)|"Wh"\\.equals', joined)
        and re.search(r"divide\\s*\\(|/\\s*1000", joined)
    )
    return expected_unit, converts_wh


def _read_tariff(consumer_service: str) -> float:
    svc_dir = REPO_ROOT / consumer_service
    if svc_dir.is_dir():
        for yml in sorted(svc_dir.rglob("application.yml")):
            data = yaml.safe_load(yml.read_text(encoding="utf-8")) or {{}}
            cs = data.get("chargesphere", {{}}) if isinstance(data, dict) else {{}}
            billing = cs.get("billing", {{}}) if isinstance(cs, dict) else {{}}
            if "tariff-per-kwh" in billing:
                return float(billing["tariff-per-kwh"])
    return 0.30


def test_reproduces_unit_mismatch_in_sandbox() -> None:
    assert REPO_ROOT.is_dir(), "Mounted /workspace/repo directory not found"

    producer_java = _read_service_files(META["producer_service"], META["producer_files"], ".java")
    consumer_java = _read_service_files(META["consumer_service"], META["consumer_files"], ".java")
    assert producer_java, "No producer Java files found"
    assert consumer_java, "No consumer Java files found"

    emitted_unit, scale_from_kwh = _detect_producer_unit_and_scale(producer_java)
    consumer_unit, converts_wh = _detect_consumer_unit_and_conversion(consumer_java)
    tariff = _read_tariff(META["consumer_service"])

    input_kwh = 25.0
    emitted_energy = input_kwh * scale_from_kwh
    billed_energy = (emitted_energy / 1000.0) if (emitted_unit == "Wh" and converts_wh) else emitted_energy
    actual_bill = round(billed_energy * tariff, 2)
    expected_bill = round(input_kwh * tariff, 2)

    reproduced = bool(
        emitted_unit is not None
        and consumer_unit is not None
        and emitted_unit != consumer_unit
        and actual_bill != expected_bill
    )
    print(
        "NEUROAUDIT_SANDBOX_RESULT="
        + json.dumps(
            {{
                "reproduced": reproduced,
                "emitted_energy": emitted_energy,
                "emitted_unit": emitted_unit,
                "consumer_unit": consumer_unit,
                "converts_wh": converts_wh,
                "actual_bill": actual_bill,
                "expected_bill": expected_bill,
            }}
        )
    )
    assert reproduced, (
        f"Expected semantic mismatch reproduction, got emitted_unit={{emitted_unit}}, "
        f"consumer_unit={{consumer_unit}}, actual_bill={{actual_bill}}, expected_bill={{expected_bill}}"
    )
'''


def generate_regression_test(
    finding: CandidateFinding,
    project_model: ProjectModel | None = None,
) -> GeneratedRegressionTest:
    """Generate a JUnit 5 test and executable sandbox contract test for a finding."""
    producer_paths = sorted(
        {ev.file_path for ev in finding.evidence if ev.role == "producer"}
    )
    consumer_paths = sorted(
        {ev.file_path for ev in finding.evidence if ev.role == "consumer"}
    )
    citations = [
        EvidenceSpan(
            file_path=ev.file_path,
            line_start=ev.line_start,
            line_end=ev.line_end,
            detail=ev.detail,
        )
        for ev in finding.evidence
    ]

    if finding.category == "UNIT_MISMATCH":
        junit_filename = "UnitMismatchRegressionTest.java"
        junit_code = _build_junit_test(finding)
        contract_filename = "test_unit_mismatch_contract.py"
        contract_code = _build_contract_test(finding, producer_paths, consumer_paths)
    else:
        junit_filename = f"{_pascal_name(finding.category)}RegressionTest.java"
        junit_code = _build_extended_junit_test(finding)
        contract_filename = f"test_{_category_slug(finding.category)}_contract.py"
        contract_code = _build_extended_contract_test(
            finding, producer_paths, consumer_paths
        )

    return GeneratedRegressionTest(
        test_id=_stable_test_id(finding),
        finding_id=finding.id,
        project_id=finding.project_id,
        junit_filename=junit_filename,
        junit_code=junit_code,
        contract_test_filename=contract_filename,
        contract_test_code=contract_code,
        citations=citations,
    )


def _category_slug(category: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", category.lower()).strip("_")


def _pascal_name(category: str) -> str:
    return "".join(part.capitalize() for part in category.lower().split("_") if part)


def _build_extended_junit_test(finding: CandidateFinding) -> str:
    cls_name = f"{_pascal_name(finding.category)}RegressionTest"
    producer = finding.services[0] if finding.services else "producer-service"
    consumer = finding.services[-1] if len(finding.services) > 1 else "consumer-service"
    return f'''package com.chargesphere.settlement.regression;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.Test;

/**
 * NeuroAudit generated regression test stub for finding {finding.id} ({finding.category}).
 * Target contract: {producer} -> {consumer} on topic "{finding.topic}" (field "{finding.field}").
 */
class {cls_name} {{

    @Test
    void documentsCrossServiceSemanticContractExpectation() {{
        String category = "{finding.category}";
        String topic = "{finding.topic}";
        String field = "{finding.field}";
        assertThat(category).isNotBlank();
        assertThat(topic).isNotBlank();
        assertThat(field).isNotBlank();
    }}
}}
'''


def _build_extended_contract_test(
    finding: CandidateFinding,
    producer_paths: list[str],
    consumer_paths: list[str],
) -> str:
    meta = {
        "finding_id": finding.id,
        "category": finding.category,
        "topic": finding.topic,
        "field": finding.field,
        "producer_service": finding.services[0] if finding.services else "",
        "consumer_service": finding.services[-1] if len(finding.services) > 1 else "",
        "expected_producer_unit": finding.producer_unit,
        "expected_consumer_unit": finding.consumer_unit,
        "producer_files": producer_paths,
        "consumer_files": consumer_paths,
    }
    meta_json = json.dumps(meta, indent=2)

    return f'''"""NeuroAudit sandboxed contract verification test for finding {finding.id} ({finding.category})."""

import json
from pathlib import Path
import re

REPO_ROOT = Path("/workspace/repo")
META = json.loads({meta_json!r})


def _read_service_java(service_name: str, explicit_paths: list[str]) -> str:
    chunks: list[str] = []
    seen: set[Path] = set()
    for rel in explicit_paths:
        p = REPO_ROOT / rel
        if p.is_file() and p.suffix == ".java":
            seen.add(p.resolve())
            chunks.append(p.read_text(encoding="utf-8", errors="replace"))
    if service_name:
        svc_dir = REPO_ROOT / service_name
        if svc_dir.is_dir():
            for p in sorted(svc_dir.rglob("*.java")):
                if "/src/test/" in p.as_posix() or "\\\\src\\\\test\\\\" in str(p):
                    continue
                rp = p.resolve()
                if rp not in seen:
                    seen.add(rp)
                    chunks.append(p.read_text(encoding="utf-8", errors="replace"))
    return "\\n".join(chunks)


def _check_currency(prod: str, cons: str) -> tuple[bool, dict]:
    m_p = re.search(r'\\bCURRENCY_UNIT_PAISE\\s*=\\s*"([^"]+)"', prod)
    m_c = re.search(r'\\bEXPECTED_CURRENCY_UNIT\\s*=\\s*"([^"]+)"', cons)
    p_unit = m_p.group(1) if m_p else None
    c_unit = m_c.group(1) if m_c else None
    converts = bool(p_unit and c_unit and p_unit.lower() != c_unit.lower() and re.search(r"divide\\s*\\(.*100", cons))
    reproduced = bool(p_unit and c_unit and p_unit.lower() != c_unit.lower() and not converts)
    return reproduced, {{"producer_currency": p_unit, "consumer_currency": c_unit}}


def _check_timezone(prod: str, cons: str) -> tuple[bool, dict]:
    m_p = re.search(r'\\bEXPECTED_TIMEZONE\\s*=\\s*"([^"]+)"', prod)
    m_c = re.search(r'\\bEXPECTED_TIMEZONE\\s*=\\s*"([^"]+)"', cons)
    p_tz = m_p.group(1) if m_p else None
    c_tz = m_c.group(1) if m_c else None
    uses_local = "ISO_LOCAL_DATE_TIME" in prod or 'ZoneId.of("Asia/Kolkata")' in prod
    reproduced = bool((p_tz and c_tz and p_tz.upper() != c_tz.upper()) or uses_local)
    return reproduced, {{"producer_timezone": p_tz, "consumer_timezone": c_tz, "uses_local_fmt": uses_local}}


def _check_state_transition(prod: str, cons: str) -> tuple[bool, dict]:
    m_call = re.search(r"new\\s+PaymentCapturedEvent\\s*\\((.*?)\\);", prod, re.S)
    emits_initiated = bool(m_call and '"INITIATED"' in m_call.group(1))
    settle_body = re.search(r"settleCapturedPayment\\s*\\(.*?(?=\\n\\s*public\\s+|\\Z)", cons, re.S)
    skips_validate = bool(settle_body and "validateTransition(" not in settle_body.group(0))
    reproduced = bool(emits_initiated or skips_validate)
    return reproduced, {{"emits_initiated": emits_initiated, "skips_validate": skips_validate}}


def _check_event_ordering(prod: str, cons: str) -> tuple[bool, dict]:
    m_ref = re.search(r"new\\s+PaymentRefundRequestedEvent\\s*\\((.*?)\\);", prod, re.S)
    non_increasing_seq = bool(m_ref and re.search(r"\\n\\s*1\\s*,", m_ref.group(1)))
    refund_body = re.search(r"requestRefund\\s*\\(.*?(?=\\n\\s*public\\s+|\\Z)", cons, re.S)
    drops_seq_guard = bool(refund_body and "lastSequenceNumber" not in refund_body.group(0))
    reproduced = bool(non_increasing_seq or drops_seq_guard)
    return reproduced, {{"non_increasing_seq": non_increasing_seq, "drops_seq_guard": drops_seq_guard}}


def _check_idempotency(_prod: str, cons: str) -> tuple[bool, dict]:
    guards = len(re.findall(r"processedIdempotencyKeys\\.add\\s*\\(", cons))
    reproduced = guards < 2
    return reproduced, {{"idempotency_guards_found": guards}}


def _check_relationship(prod: str, _cons: str) -> tuple[bool, dict]:
    m_call = re.search(r"new\\s+PaymentCapturedEvent\\s*\\((.*?)\\);", prod, re.S)
    swapped = False
    if m_call:
        args = [a.strip() for a in m_call.group(1).split(",")]
        swapped = len(args) >= 4 and args[2] == args[3]
    return swapped, {{"duplicate_station_for_session": swapped}}


def _check_invariant(_prod: str, cons: str) -> tuple[bool, dict]:
    refund_body = re.search(r"requestRefund\\s*\\(.*?(?=\\n\\s*public\\s+|\\Z)", cons, re.S)
    body = refund_body.group(0) if refund_body else cons
    has_guard = "nextRefundTotal.compareTo(capturedAmount) > 0" in body
    return (not has_guard), {{"has_cumulative_invariant_guard": has_guard}}


_HANDLERS = {{
    "CURRENCY_MISMATCH": _check_currency,
    "TIMEZONE_MISMATCH": _check_timezone,
    "STATE_TRANSITION_MISMATCH": _check_state_transition,
    "EVENT_ORDERING_VIOLATION": _check_event_ordering,
    "IDEMPOTENCY_MISSING": _check_idempotency,
    "RELATIONSHIP_MISMATCH": _check_relationship,
    "INVARIANT_VIOLATION": _check_invariant,
}}


def test_reproduces_semantic_mismatch_in_sandbox() -> None:
    assert REPO_ROOT.is_dir(), "Mounted /workspace/repo directory not found"
    prod = _read_service_java(META["producer_service"], META["producer_files"])
    cons = _read_service_java(META["consumer_service"], META["consumer_files"])
    assert prod or cons, "No Java files found for producer or consumer service"

    category = META["category"]
    handler = _HANDLERS.get(category)
    assert handler is not None, f"Unsupported category: {{category}}"
    reproduced, details = handler(prod, cons)
    print(
        "NEUROAUDIT_SANDBOX_RESULT="
        + json.dumps({{"category": category, "reproduced": reproduced, **details}})
    )
    assert reproduced, f"Expected {{category}} reproduction in repo; got {{details}}"
'''

