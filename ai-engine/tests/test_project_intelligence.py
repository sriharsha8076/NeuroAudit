"""Tests for Project Intelligence extraction (services, Kafka links, units, tables, evidence)."""

from pathlib import Path
import subprocess

from fastapi.testclient import TestClient

from ingestion.ingestor import ingest_directory
from main import app
from project_intelligence import extract_project_model

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_CHARGESPHERE = REPO_ROOT / "demo" / "chargesphere"


def _assert_valid_evidence(ev: dict) -> None:
    assert ev["file_path"]
    assert ev["line_start"] >= 1
    assert ev["line_end"] >= ev["line_start"]


def test_project_model_on_correct_chargesphere_main() -> None:
    inventory = ingest_directory(DEMO_CHARGESPHERE, source_ref="demo/chargesphere", project_id="p-main")
    model = extract_project_model(inventory)

    svc_by_name = {s.name: s for s in model.services}
    assert set(svc_by_name.keys()) == {"charging-service", "billing-service", "settlement-service"}
    assert svc_by_name["charging-service"].port == 8081
    assert svc_by_name["billing-service"].port == 8082
    assert svc_by_name["settlement-service"].port == 8083

    endpoint_sigs = {(e.service, e.method, e.path) for e in model.endpoints}
    assert ("charging-service", "POST", "/api/charging/sessions") in endpoint_sigs
    assert ("billing-service", "GET", "/api/billing/records/{sessionId}") in endpoint_sigs
    assert ("settlement-service", "GET", "/api/settlements/{paymentId}") in endpoint_sigs

    prod_by_topic = {p.topic: p for p in model.kafka_producers}
    assert {"energy.consumed", "payment.captured", "payment.refund.requested", "settlement.completed"} <= set(prod_by_topic.keys())
    producer = prod_by_topic["energy.consumed"]
    assert producer.service == "charging-service"
    assert producer.topic == "energy.consumed"
    assert producer.event_type == "EnergyConsumedEvent"
    assert producer.field_units.get("energy") == "kWh"

    cons_by_topic = {c.topic: c for c in model.kafka_consumers}
    assert {"energy.consumed", "payment.captured", "payment.refund.requested"} <= set(cons_by_topic.keys())
    consumer = cons_by_topic["energy.consumed"]
    assert consumer.service == "billing-service"
    assert consumer.topic == "energy.consumed"
    assert consumer.event_type == "EnergyConsumedEvent"
    assert consumer.field_units.get("energy") == "kWh"

    links_by_topic = {l.topic: l for l in model.event_links}
    assert {"energy.consumed", "payment.captured", "payment.refund.requested"} <= set(links_by_topic.keys())
    link = links_by_topic["energy.consumed"]
    assert link.topic == "energy.consumed"
    assert link.producer_service == "charging-service"
    assert link.consumer_service == "billing-service"

    energy_cmp = next(f for f in link.shared_fields if f.field_name == "energy")
    assert energy_cmp.producer_unit == "kWh"
    assert energy_cmp.consumer_unit == "kWh"
    assert len(energy_cmp.producer_signals) >= 1
    assert len(energy_cmp.consumer_signals) >= 1

    # Verify every extracted fact has valid file + line-range evidence
    data = model.model_dump()
    for svc in data["services"]:
        assert svc["evidence"]
        for ev in svc["evidence"]:
            _assert_valid_evidence(ev)
    for ep in data["endpoints"]:
        _assert_valid_evidence(ep["evidence"])
    for sig in energy_cmp.producer_signals + energy_cmp.consumer_signals:
        _assert_valid_evidence(sig.evidence.model_dump())


def test_project_model_via_zip_endpoint_detects_wh_and_kwh_on_bug_branch() -> None:
    proc = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "archive", "--format=zip", "bug/unit-mismatch:demo/chargesphere"],
        capture_output=True,
        check=True,
    )
    client = TestClient(app)
    resp = client.post(
        "/project-model/zip",
        files={"file": ("chargesphere-bug.zip", proc.stdout, "application/zip")},
        data={"project_id": "p-bug"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["project_id"] == "p-bug"

    svc_names = {s["name"] for s in data["services"]}
    assert svc_names == {"charging-service", "billing-service"}

    assert len(data["event_links"]) == 1
    link = data["event_links"][0]
    assert link["topic"] == "energy.consumed"
    assert link["producer_service"] == "charging-service"
    assert link["consumer_service"] == "billing-service"

    energy_cmp = next(f for f in link["shared_fields"] if f["field_name"] == "energy")
    assert energy_cmp["producer_unit"] == "Wh"
    assert energy_cmp["consumer_unit"] == "kWh"
    assert any("ChargingEventProducer.java" in s["evidence"]["file_path"] for s in energy_cmp["producer_signals"])
    assert any("BillingService.java" in s["evidence"]["file_path"] for s in energy_cmp["consumer_signals"])


def test_project_model_extracts_sql_jpa_tables_json_schema_and_openapi(tmp_path: Path) -> None:
    svc = tmp_path / "ledger-service"
    (svc / "src" / "main" / "java" / "com" / "acme" / "ledger").mkdir(parents=True)
    (svc / "src" / "main" / "resources" / "db").mkdir(parents=True)
    (svc / "contracts").mkdir(parents=True)

    (svc / "pom.xml").write_text(
        "<project><modelVersion>4.0.0</modelVersion>"
        "<groupId>com.acme</groupId><artifactId>ledger-service</artifactId><version>1.0.0</version></project>",
        encoding="utf-8",
    )
    (svc / "src" / "main" / "java" / "com" / "acme" / "ledger" / "InvoiceEntity.java").write_text(
        "package com.acme.ledger;\n"
        "import jakarta.persistence.*;\n"
        "@Entity\n"
        "@Table(name = \"invoices\")\n"
        "public class InvoiceEntity {\n"
        "  private Long id;\n"
        "  private Long amountPaise;\n"
        "}\n",
        encoding="utf-8",
    )
    (svc / "src" / "main" / "resources" / "db" / "V1__invoices.sql").write_text(
        "CREATE TABLE invoices (\n  id BIGINT PRIMARY KEY,\n  amount_paise BIGINT NOT NULL\n);\n",
        encoding="utf-8",
    )
    (svc / "contracts" / "payment.schema.json").write_text(
        '{"$schema":"https://json-schema.org/draft/2020-12/schema","properties":{"amount":{"type":"integer","unit":"paise"}}}',
        encoding="utf-8",
    )
    (svc / "contracts" / "openapi.yaml").write_text(
        "openapi: 3.0.3\ninfo:\n  title: Ledger\npaths:\n  /api/invoices:\n    get:\n      responses:\n        '200':\n          description: OK\n",
        encoding="utf-8",
    )

    inventory = ingest_directory(tmp_path, source_ref="synthetic")
    model = extract_project_model(inventory)

    assert len(model.database_tables) == 2
    assert {(t.table_name, t.source) for t in model.database_tables} == {
        ("invoices", "jpa"),
        ("invoices", "sql"),
    }
    assert any(ep.path == "/api/invoices" and ep.source == "openapi" for ep in model.endpoints)

    contract = next(e for e in model.events if e.role == "contract")
    amt = next(f for f in contract.fields if f.name == "amount")
    assert amt.inferred_unit == "paise"
