"""Tests for Java, pom.xml, YAML, JSON, OpenAPI, SQL, and Markdown parsers."""

from pathlib import Path

from parsers.router import parse_file

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_CHARGESPHERE = REPO_ROOT / "demo" / "chargesphere"


def test_java_parser_extracts_class_fields_annotations_comments_and_calls() -> None:
    producer_path = (
        DEMO_CHARGESPHERE
        / "charging-service/src/main/java/com/chargesphere/charging/kafka/ChargingEventProducer.java"
    )
    doc = parse_file("ChargingEventProducer.java", producer_path.read_text(encoding="utf-8"))
    assert doc.file_type == "java"
    assert doc.parse_error is None

    parsed = doc.data
    assert parsed["package"] == "com.chargesphere.charging.kafka"
    assert len(parsed["types"]) == 1

    cls = parsed["types"][0]
    assert cls["name"] == "ChargingEventProducer"
    assert cls["kind"] == "class"
    assert any(a["name"] == "Service" for a in cls["annotations"])

    fields_by_name = {f["name"]: f for f in cls["fields"]}
    assert "ENERGY_UNIT_KWH" in fields_by_name
    assert fields_by_name["ENERGY_UNIT_KWH"]["initializer"] == '"kWh"'
    assert fields_by_name["ENERGY_UNIT_KWH"]["line_start"] > 0

    methods_by_name = {m["name"]: m for m in cls["methods"]}
    pub = methods_by_name["publishEnergyConsumed"]
    assert any(c["target"] == "kafkaTemplate" and c["method_name"] == "send" for c in pub["calls"])

    listener_path = (
        DEMO_CHARGESPHERE
        / "billing-service/src/main/java/com/chargesphere/billing/kafka/EnergyConsumedListener.java"
    )
    listener_doc = parse_file("EnergyConsumedListener.java", listener_path.read_text(encoding="utf-8"))
    listener_cls = listener_doc.data["types"][0]
    on_msg = listener_cls["methods"][0]
    kafka_anns = [a for a in on_msg["annotations"] if a["name"] == "KafkaListener"]
    assert len(kafka_anns) == 1
    assert "topics" in kafka_anns[0]["arguments"]

    record_path = (
        DEMO_CHARGESPHERE
        / "billing-service/src/main/java/com/chargesphere/billing/model/BillingRecord.java"
    )
    record_doc = parse_file("BillingRecord.java", record_path.read_text(encoding="utf-8"))
    rec = record_doc.data["types"][0]
    assert rec["kind"] == "record"
    assert rec["name"] == "BillingRecord"
    assert {f["name"] for f in rec["fields"]} >= {"sessionId", "energyKwh", "totalCost"}


def test_pom_parser_extracts_modules_dependencies_and_blocks_xxe() -> None:
    parent_pom = (DEMO_CHARGESPHERE / "pom.xml").read_text(encoding="utf-8")
    doc = parse_file("pom.xml", parent_pom)
    assert doc.file_type == "pom"
    assert doc.parse_error is None
    assert doc.data["artifact_id"] == "chargesphere-parent"
    assert [m["name"] for m in doc.data["modules"]] == ["charging-service", "billing-service", "settlement-service"]

    svc_pom = (DEMO_CHARGESPHERE / "billing-service/pom.xml").read_text(encoding="utf-8")
    svc_doc = parse_file("billing-service/pom.xml", svc_pom)
    artifacts = {d["artifact_id"] for d in svc_doc.data["dependencies"]}
    assert "spring-kafka" in artifacts
    assert "spring-boot-starter-web" in artifacts

    xxe_pom = """<?xml version="1.0"?>
    <!DOCTYPE foo [ <!ENTITY xxe SYSTEM "file:///etc/passwd"> ]>
    <project><artifactId>&xxe;</artifactId></project>
    """
    xxe_doc = parse_file("pom.xml", xxe_pom)
    assert xxe_doc.parse_error is not None


def test_yaml_and_json_parsers_extract_keys_and_schemas_with_lines() -> None:
    yml_text = (
        DEMO_CHARGESPHERE / "billing-service/src/main/resources/application.yml"
    ).read_text(encoding="utf-8")
    yml_doc = parse_file("application.yml", yml_text)
    assert yml_doc.file_type == "yaml"
    entries = {e["key_path"]: e for e in yml_doc.data["entries"]}
    assert entries["server.port"]["value"] == 8082
    assert entries["chargesphere.billing.tariff-per-kwh"]["value"] == 0.3
    assert entries["chargesphere.kafka.topics.energy-consumed"]["line_start"] > 1

    json_schema = """{
      "$schema": "https://json-schema.org/draft/2020-12/schema",
      "type": "object",
      "properties": {
        "energy": {
          "type": "number",
          "unit": "kWh",
          "description": "Energy delivered"
        }
      }
    }"""
    json_doc = parse_file("contracts/energy.schema.json", json_schema)
    assert json_doc.file_type == "json"
    assert json_doc.data["root_kind"] == "json_schema"
    props = {p["name"]: p for p in json_doc.data["schema_properties"]}
    assert props["energy"]["unit"] == "kWh"
    assert props["energy"]["line_start"] == 5


def test_openapi_parser_supports_yaml_and_json_specs() -> None:
    openapi_yaml = """
openapi: 3.0.3
info:
  title: ChargeSphere API
  version: 1.0.0
paths:
  /api/charging/sessions:
    post:
      operationId: recordSession
      requestBody:
        content:
          application/json:
            schema:
              $ref: '#/components/schemas/ChargingSessionRequest'
      responses:
        '202':
          description: Accepted
components:
  schemas:
    ChargingSessionRequest:
      type: object
      properties:
        energy:
          type: number
          x-unit: kWh
"""
    doc = parse_file("openapi.yaml", openapi_yaml)
    assert doc.file_type == "openapi"
    assert doc.parse_error is None
    assert doc.data["title"] == "ChargeSphere API"
    assert len(doc.data["endpoints"]) == 1
    ep = doc.data["endpoints"][0]
    assert ep["method"] == "POST"
    assert ep["path"] == "/api/charging/sessions"
    assert ep["request_schema"] == "ChargingSessionRequest"
    assert doc.data["schemas"][0]["properties"][0]["unit"] == "kWh"


def test_sql_and_markdown_parsers() -> None:
    sql_text = """
CREATE TABLE billing_records (
    id BIGINT PRIMARY KEY,
    session_id VARCHAR(64) NOT NULL,
    energy_kwh NUMERIC(12, 4) NOT NULL,
    total_cost NUMERIC(12, 2) NOT NULL CHECK (total_cost >= 0)
);
"""
    sql_doc = parse_file("V1__init.sql", sql_text)
    assert sql_doc.file_type == "sql"
    assert sql_doc.parse_error is None
    table = sql_doc.data["tables"][0]
    assert table["table_name"] == "billing_records"
    assert [c["name"] for c in table["columns"]] == [
        "id",
        "session_id",
        "energy_kwh",
        "total_cost",
    ]
    assert table["line_start"] == 2

    md_text = (DEMO_CHARGESPHERE / "README.md").read_text(encoding="utf-8")
    md_doc = parse_file("README.md", md_text)
    assert md_doc.file_type == "markdown"
    assert md_doc.parse_error is None
    assert md_doc.data["headings"][0]["text"] == "ChargeSphere Demo Application"
    assert len(md_doc.data["bullets"]) >= 2
    assert len(md_doc.data["code_blocks"]) >= 1
