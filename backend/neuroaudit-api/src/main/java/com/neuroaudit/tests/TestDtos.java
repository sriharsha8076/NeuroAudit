package com.neuroaudit.tests;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.neuroaudit.analysis.AiEngineDtos.AiEvidenceSpan;
import com.neuroaudit.common.JsonSupport;
import com.neuroaudit.findings.FindingEntity;
import java.time.Instant;
import java.util.List;
import java.util.UUID;

/** DTOs representing generated regression tests and Docker sandbox execution outcomes. */
public final class TestDtos {

    private static final TypeReference<List<AiEvidenceSpan>> CITATIONS_TYPE = new TypeReference<>() {};

    private TestDtos() {}

    public record GeneratedTestResponse(
            UUID id,
            UUID findingId,
            FindingEntity.Status findingStatus,
            String externalTestId,
            String language,
            String junitFilename,
            String junitCode,
            String contractTestFilename,
            String contractTestCode,
            List<AiEvidenceSpan> citations,
            boolean executed,
            Boolean reproduced,
            String resultingStatus,
            Integer exitCode,
            boolean timedOut,
            String sandboxImage,
            List<String> dockerFlags,
            String stdout,
            String stderr,
            Integer durationMs,
            Instant createdAt,
            Instant executedAt
    ) {
        public static GeneratedTestResponse from(
                GeneratedTestEntity entity,
                FindingEntity.Status findingStatus,
                ObjectMapper mapper) {
            return new GeneratedTestResponse(
                    entity.getId(),
                    entity.getFinding().getId(),
                    findingStatus,
                    entity.getExternalTestId(),
                    entity.getLanguage(),
                    entity.getJunitFilename(),
                    entity.getJunitCode(),
                    entity.getContractTestFilename(),
                    entity.getContractTestCode(),
                    JsonSupport.readValue(mapper, entity.getCitationsJson(), CITATIONS_TYPE, List.of()),
                    entity.isExecuted(),
                    entity.getReproduced(),
                    entity.getResultingStatus(),
                    entity.getExitCode(),
                    entity.isTimedOut(),
                    entity.getSandboxImage(),
                    JsonSupport.readStringList(mapper, entity.getDockerFlagsJson()),
                    entity.getStdout(),
                    entity.getStderr(),
                    entity.getDurationMs(),
                    entity.getCreatedAt(),
                    entity.getExecutedAt());
        }
    }
}
