"""Unit and integration tests for the deterministic unit-mismatch detector (S06)."""

from pathlib import Path
import subprocess

from fastapi.testclient import TestClient

from detection import run_deterministic_detection
from ingestion.ingestor import ingest_directory
from main import app
from project_intelligence import extract_project_model
from project_intelligence.models import (
    EventLinkInfo,
    EvidenceSpan,
    FieldComparisonInfo,
    ProjectModel,
    UnitSignal,
)
from semantic_rules import evaluate_unit_pair

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_CHARGESPHERE = REPO_ROOT / "demo" / "chargesphere"


def test_detector_fires_on_bug_branch_with_line_level_evidence() -> None:
    proc = subprocess.run(
        [
            "git",
            "-C",
            str(REPO_ROOT),
            "archive",
            "--format=zip",
            "bug/unit-mismatch:demo/chargesphere",
        ],
        capture_output=True,
        check=True,
    )

    client = TestClient(app)
    resp = client.post(
        "/detect/zip",
        files={"file": ("chargesphere-bug.zip", proc.stdout, "application/zip")},
        data={"project_id": "proj-bug-1"},
    )
    assert resp.status_code == 200
    result = resp.json()
    assert result["project_id"] == "proj-bug-1"
    assert result["checked_links"] == 1
    assert len(result["findings"]) == 1

    finding = result["findings"][0]
    assert finding["status"] == "CANDIDATE"
    assert finding["category"] == "UNIT_MISMATCH"
    assert finding["severity"] == "CRITICAL"
    assert finding["services"] == ["charging-service", "billing-service"]
    assert finding["event"] == "EnergyConsumedEvent"
    assert finding["topic"] == "energy.consumed"
    assert finding["field"] == "energy"
    assert finding["producer_unit"] == "Wh"
    assert finding["consumer_unit"] == "kWh"
    assert finding["scale_factor"] == 1000.0
    assert finding["project_id"] == "proj-bug-1"

    evidence = finding["evidence"]
    assert len(evidence) >= 2
    assert any(
        ev["role"] == "producer" and "ChargingEventProducer.java" in ev["file_path"]
        for ev in evidence
    )
    assert any(
        ev["role"] == "consumer" and "BillingService.java" in ev["file_path"]
        for ev in evidence
    )
    for ev in evidence:
        assert ev["file_path"]
        assert ev["line_start"] >= 1
        assert ev["line_end"] >= ev["line_start"]


def test_detector_is_silent_on_correct_chargesphere_version() -> None:
    inventory = ingest_directory(
        DEMO_CHARGESPHERE, source_ref="demo/chargesphere", project_id="proj-ok-1"
    )
    model = extract_project_model(inventory)
    result = run_deterministic_detection(model)

    assert result.project_id == "proj-ok-1"
    assert result.checked_links == 3
    assert result.findings == []

    # Also verify via FastAPI /detect/zip endpoint using committed main source archive
    proc_main = subprocess.run(
        [
            "git",
            "-C",
            str(REPO_ROOT),
            "archive",
            "--format=zip",
            "main:demo/chargesphere",
        ],
        capture_output=True,
        check=True,
    )
    client = TestClient(app)
    resp = client.post(
        "/detect/zip",
        files={"file": ("chargesphere-ok.zip", proc_main.stdout, "application/zip")},
        data={"project_id": "proj-ok-zip"},
    )
    assert resp.status_code == 200
    assert resp.json()["findings"] == []


def test_unit_compatibility_rules_and_missing_unit_safety() -> None:
    wh_vs_kwh = evaluate_unit_pair("Wh", "kWh")
    assert wh_vs_kwh is not None
    assert wh_vs_kwh.is_mismatch is True
    assert wh_vs_kwh.severity == "CRITICAL"
    assert wh_vs_kwh.scale_factor == 1000.0

    paise_vs_rupees = evaluate_unit_pair("paise", "rupees")
    assert paise_vs_rupees is not None
    assert paise_vs_rupees.severity == "CRITICAL"
    assert paise_vs_rupees.scale_factor == 100.0

    assert evaluate_unit_pair("kWh", "kWh") is None
    assert evaluate_unit_pair("INR", "rupees") is None
    assert evaluate_unit_pair("kWh", None) is None

    # Synthetic model with unannotated consumer should stay silent (no false positive)
    ev_p = EvidenceSpan(file_path="Producer.java", line_start=10, line_end=10)
    model_unannotated = ProjectModel(
        project_id="proj-unannotated",
        source_type="directory",
        source_ref="test",
        event_links=[
            EventLinkInfo(
                topic="energy.consumed",
                producer_service="svc-a",
                consumer_service="svc-b",
                producer_event="EnergyEvent",
                consumer_event="EnergyEvent",
                shared_fields=[
                    FieldComparisonInfo(
                        field_name="energy",
                        producer_unit="Wh",
                        consumer_unit=None,
                        producer_signals=[
                            UnitSignal(
                                field_name="energy",
                                unit="Wh",
                                source_kind="constant",
                                detail="UNIT=Wh",
                                evidence=ev_p,
                            )
                        ],
                    )
                ],
            )
        ],
    )
    assert run_deterministic_detection(model_unannotated).findings == []
