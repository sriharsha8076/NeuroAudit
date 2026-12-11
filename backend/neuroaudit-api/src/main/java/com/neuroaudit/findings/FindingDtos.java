package com.neuroaudit.findings;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.neuroaudit.common.JsonSupport;
import com.neuroaudit.evidence.EvidenceDto;
import java.time.Instant;
import java.util.List;
import java.util.UUID;

/** DTOs for semantic findings and grounded AI investigation diagnoses. */
public final class FindingDtos {

    private FindingDtos() {}

    public record FindingSummaryDto(
            UUID id,
            UUID projectId,
            UUID analysisJobId,
            String externalFindingId,
            FindingEntity.Status status,
            String category,
            String severity,
            List<String> services,
            String eventName,
            String topic,
            String fieldName,
            String producerUnit,
            String consumerUnit,
            Double scaleFactor,
            String title,
            String summary,
            boolean hasDiagnosis,
            Instant createdAt,
            Instant updatedAt
    ) {
        public static FindingSummaryDto from(FindingEntity entity, ObjectMapper mapper) {
            return new FindingSummaryDto(
                    entity.getId(),
                    entity.getProject().getId(),
                    entity.getAnalysisJob() != null ? entity.getAnalysisJob().getId() : null,
                    entity.getExternalFindingId(),
                    entity.getStatus(),
                    entity.getCategory(),
                    entity.getSeverity(),
                    JsonSupport.readStringList(mapper, entity.getServicesJson()),
                    entity.getEventName(),
                    entity.getTopic(),
                    entity.getFieldName(),
                    entity.getProducerUnit(),
                    entity.getConsumerUnit(),
                    entity.getScaleFactor(),
                    entity.getTitle(),
                    entity.getSummary(),
                    entity.getDiagnosisJson() != null && !entity.getDiagnosisJson().isBlank(),
                    entity.getCreatedAt(),
                    entity.getUpdatedAt());
        }
    }

    public record FindingDetailDto(
            UUID id,
            UUID projectId,
            UUID analysisJobId,
            String externalFindingId,
            FindingEntity.Status status,
            String category,
            String severity,
            List<String> services,
            String eventName,
            String topic,
            String fieldName,
            String producerUnit,
            String consumerUnit,
            Double scaleFactor,
            String title,
            String summary,
            JsonNode diagnosis,
            List<EvidenceDto> evidence,
            Instant createdAt,
            Instant updatedAt
    ) {
        public static FindingDetailDto from(
                FindingEntity entity, List<EvidenceDto> evidence, ObjectMapper mapper) {
            return new FindingDetailDto(
                    entity.getId(),
                    entity.getProject().getId(),
                    entity.getAnalysisJob() != null ? entity.getAnalysisJob().getId() : null,
                    entity.getExternalFindingId(),
                    entity.getStatus(),
                    entity.getCategory(),
                    entity.getSeverity(),
                    JsonSupport.readStringList(mapper, entity.getServicesJson()),
                    entity.getEventName(),
                    entity.getTopic(),
                    entity.getFieldName(),
                    entity.getProducerUnit(),
                    entity.getConsumerUnit(),
                    entity.getScaleFactor(),
                    entity.getTitle(),
                    entity.getSummary(),
                    JsonSupport.readJsonNode(mapper, entity.getDiagnosisJson()),
                    evidence,
                    entity.getCreatedAt(),
                    entity.getUpdatedAt());
        }
    }
}
