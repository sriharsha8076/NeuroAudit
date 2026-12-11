"""Pydantic models for NeuroAudit's evidence-grounded ProjectModel."""

from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field


class EvidenceSpan(BaseModel):
    """Exact file path and 1-indexed line range backing an extracted fact."""

    file_path: str
    line_start: int
    line_end: int
    detail: str | None = None


class UnitSignal(BaseModel):
    """Observed unit clue with source kind and line-level evidence."""

    field_name: str
    unit: str
    source_kind: Literal["constant", "literal", "schema", "comment", "field_name", "config"]
    confidence: Literal["high", "medium", "low"] = "high"
    detail: str
    evidence: EvidenceSpan


class ConfigPropertyInfo(BaseModel):
    """Non-secret configuration property attached to a service."""

    key: str
    value: Any = None
    evidence: EvidenceSpan


class ServiceInfo(BaseModel):
    """Detected microservice module and its metadata."""

    name: str
    root_path: str
    group_id: str | None = None
    artifact_id: str | None = None
    version: str | None = None
    port: int | None = None
    packages: list[str] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)
    config_properties: list[ConfigPropertyInfo] = Field(default_factory=list)
    evidence: list[EvidenceSpan] = Field(default_factory=list)


class RestEndpointInfo(BaseModel):
    """REST controller endpoint or OpenAPI operation."""

    service: str
    method: str
    path: str
    handler_class: str | None = None
    handler_method: str | None = None
    request_type: str | None = None
    response_type: str | None = None
    source: Literal["java", "openapi"] = "java"
    evidence: EvidenceSpan


class EventFieldInfo(BaseModel):
    """Field within an event or contract schema with inferred unit."""

    name: str
    field_type: str
    inferred_unit: str | None = None
    unit_signals: list[UnitSignal] = Field(default_factory=list)
    evidence: EvidenceSpan


class EventSchemaInfo(BaseModel):
    """Event or schema model owned/used by a service."""

    name: str
    qualified_name: str | None = None
    service: str
    role: Literal["producer", "consumer", "shared_schema", "contract"] = "shared_schema"
    fields: list[EventFieldInfo] = Field(default_factory=list)
    evidence: EvidenceSpan


class KafkaProducerInfo(BaseModel):
    """Kafka producer method using KafkaTemplate."""

    service: str
    class_name: str
    method_name: str
    topic: str
    topic_raw: str
    event_type: str | None = None
    field_units: dict[str, str] = Field(default_factory=dict)
    unit_signals: list[UnitSignal] = Field(default_factory=list)
    evidence: list[EvidenceSpan] = Field(default_factory=list)


class KafkaConsumerInfo(BaseModel):
    """Kafka listener method annotated with @KafkaListener."""

    service: str
    class_name: str
    method_name: str
    topic: str
    topic_raw: str
    group_id: str | None = None
    event_type: str | None = None
    field_units: dict[str, str] = Field(default_factory=dict)
    unit_signals: list[UnitSignal] = Field(default_factory=list)
    evidence: list[EvidenceSpan] = Field(default_factory=list)


class FieldComparisonInfo(BaseModel):
    """Side-by-side field semantics across a producer -> consumer event link."""

    field_name: str
    producer_type: str | None = None
    consumer_type: str | None = None
    producer_unit: str | None = None
    consumer_unit: str | None = None
    producer_signals: list[UnitSignal] = Field(default_factory=list)
    consumer_signals: list[UnitSignal] = Field(default_factory=list)


class EventLinkInfo(BaseModel):
    """Cross-service Kafka topic link connecting producer and consumer."""

    topic: str
    producer_service: str
    consumer_service: str
    producer_event: str | None = None
    consumer_event: str | None = None
    shared_fields: list[FieldComparisonInfo] = Field(default_factory=list)
    evidence: list[EvidenceSpan] = Field(default_factory=list)


class DatabaseTableInfo(BaseModel):
    """Database table referenced by SQL DDL or JPA entity annotations."""

    service: str
    table_name: str
    columns: list[str] = Field(default_factory=list)
    source: Literal["sql", "jpa"]
    evidence: EvidenceSpan


class ServiceApiCallInfo(BaseModel):
    """Cross-service HTTP/client call detected in Java code."""

    source_service: str
    target_service: str | None = None
    client_kind: str
    target_expression: str
    evidence: EvidenceSpan


class BusinessRuleInfo(BaseModel):
    """Documented business rule or invariant extracted from Markdown docs."""

    source_file: str
    service: str | None = None
    rule_text: str
    evidence: EvidenceSpan


class ProjectModel(BaseModel):
    """Complete evidence-grounded architectural and semantic model of a project."""

    project_id: str | None = None
    source_type: str
    source_ref: str
    services: list[ServiceInfo] = Field(default_factory=list)
    endpoints: list[RestEndpointInfo] = Field(default_factory=list)
    events: list[EventSchemaInfo] = Field(default_factory=list)
    kafka_producers: list[KafkaProducerInfo] = Field(default_factory=list)
    kafka_consumers: list[KafkaConsumerInfo] = Field(default_factory=list)
    event_links: list[EventLinkInfo] = Field(default_factory=list)
    database_tables: list[DatabaseTableInfo] = Field(default_factory=list)
    api_calls: list[ServiceApiCallInfo] = Field(default_factory=list)
    business_rules: list[BusinessRuleInfo] = Field(default_factory=list)
