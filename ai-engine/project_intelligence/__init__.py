"""Project Intelligence package for extracting microservice architecture models."""

from project_intelligence.extractor import extract_project_model
from project_intelligence.models import (
    BusinessRuleInfo,
    DatabaseTableInfo,
    EventFieldInfo,
    EventLinkInfo,
    EventSchemaInfo,
    EvidenceSpan,
    FieldComparisonInfo,
    KafkaConsumerInfo,
    KafkaProducerInfo,
    ProjectModel,
    RestEndpointInfo,
    ServiceApiCallInfo,
    ServiceInfo,
    UnitSignal,
)

__all__ = [
    "BusinessRuleInfo",
    "DatabaseTableInfo",
    "EventFieldInfo",
    "EventLinkInfo",
    "EventSchemaInfo",
    "EvidenceSpan",
    "FieldComparisonInfo",
    "KafkaConsumerInfo",
    "KafkaProducerInfo",
    "ProjectModel",
    "RestEndpointInfo",
    "ServiceApiCallInfo",
    "ServiceInfo",
    "UnitSignal",
    "extract_project_model",
]
