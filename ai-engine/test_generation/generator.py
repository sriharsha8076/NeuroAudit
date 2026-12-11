"""Deterministic generator for JUnit 5 and sandboxed pytest regression tests."""

from __future__ import annotations

import hashlib
import json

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

    return GeneratedRegressionTest(
        test_id=_stable_test_id(finding),
        finding_id=finding.id,
        project_id=finding.project_id,
        junit_filename="UnitMismatchRegressionTest.java",
        junit_code=_build_junit_test(finding),
        contract_test_filename="test_unit_mismatch_contract.py",
        contract_test_code=_build_contract_test(
            finding, producer_paths, consumer_paths
        ),
        citations=citations,
    )
