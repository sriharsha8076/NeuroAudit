package com.neuroaudit.analysis;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.PropertyNamingStrategies;
import com.fasterxml.jackson.databind.annotation.JsonNaming;
import java.util.List;

/** Jackson snake_case DTOs matching the Python AI Engine FastAPI contract. */
public final class AiEngineDtos {

    private AiEngineDtos() {}

    @JsonIgnoreProperties(ignoreUnknown = true)
    @JsonNaming(PropertyNamingStrategies.SnakeCaseStrategy.class)
    public record AiEvidenceSpan(
            String filePath,
            int lineStart,
            int lineEnd,
            String detail
    ) {}

    @JsonIgnoreProperties(ignoreUnknown = true)
    @JsonNaming(PropertyNamingStrategies.SnakeCaseStrategy.class)
    public record AiServiceInfo(
            String name,
            String rootPath,
            String groupId,
            String artifactId,
            String version,
            Integer port,
            List<String> packages,
            List<String> dependencies,
            List<AiEvidenceSpan> evidence
    ) {}

    @JsonIgnoreProperties(ignoreUnknown = true)
    @JsonNaming(PropertyNamingStrategies.SnakeCaseStrategy.class)
    public record AiEventLinkInfo(
            String topic,
            String producerService,
            String consumerService,
            String producerEvent,
            String consumerEvent,
            List<AiEvidenceSpan> evidence
    ) {}

    @JsonIgnoreProperties(ignoreUnknown = true)
    @JsonNaming(PropertyNamingStrategies.SnakeCaseStrategy.class)
    public record AiServiceApiCallInfo(
            String sourceService,
            String targetService,
            String clientKind,
            String targetExpression,
            AiEvidenceSpan evidence
    ) {}

    @JsonIgnoreProperties(ignoreUnknown = true)
    @JsonNaming(PropertyNamingStrategies.SnakeCaseStrategy.class)
    public record AiProjectModel(
            String projectId,
            String sourceType,
            String sourceRef,
            List<AiServiceInfo> services,
            List<AiEventLinkInfo> eventLinks,
            List<AiServiceApiCallInfo> apiCalls
    ) {}

    public record AiProjectModelResult(
            JsonNode rawJson,
            AiProjectModel model
    ) {}

    @JsonIgnoreProperties(ignoreUnknown = true)
    @JsonNaming(PropertyNamingStrategies.SnakeCaseStrategy.class)
    public record AiFindingEvidence(
            String filePath,
            int lineStart,
            int lineEnd,
            String service,
            String role,
            String sourceKind,
            String detail
    ) {}

    @JsonIgnoreProperties(ignoreUnknown = true)
    @JsonNaming(PropertyNamingStrategies.SnakeCaseStrategy.class)
    public record AiCandidateFinding(
            String id,
            String projectId,
            String status,
            String category,
            String severity,
            List<String> services,
            String event,
            String topic,
            String field,
            String producerUnit,
            String consumerUnit,
            Double scaleFactor,
            String title,
            String summary,
            List<AiFindingEvidence> evidence
    ) {}

    @JsonIgnoreProperties(ignoreUnknown = true)
    @JsonNaming(PropertyNamingStrategies.SnakeCaseStrategy.class)
    public record AiDetectionResult(
            String projectId,
            List<AiCandidateFinding> findings,
            int checkedLinks,
            int checkedFields
    ) {}

    @JsonNaming(PropertyNamingStrategies.SnakeCaseStrategy.class)
    public record AiGitHubIngestRequest(
            String repoUrl,
            String branch,
            String projectId
    ) {}

    @JsonIgnoreProperties(ignoreUnknown = true)
    @JsonNaming(PropertyNamingStrategies.SnakeCaseStrategy.class)
    public record AiRagIndexResponse(
            String projectId,
            int chunksIndexed,
            List<String> services
    ) {}

    @JsonNaming(PropertyNamingStrategies.SnakeCaseStrategy.class)
    public record AiInvestigateRequest(
            String projectId,
            AiCandidateFinding finding
    ) {}

    @JsonNaming(PropertyNamingStrategies.SnakeCaseStrategy.class)
    public record AiGenerateTestRequest(
            AiCandidateFinding finding,
            JsonNode projectModel
    ) {}

    @JsonIgnoreProperties(ignoreUnknown = true)
    @JsonNaming(PropertyNamingStrategies.SnakeCaseStrategy.class)
    public record AiGeneratedRegressionTest(
            String testId,
            String findingId,
            String projectId,
            String language,
            String junitFilename,
            String junitCode,
            String contractTestFilename,
            String contractTestCode,
            List<AiEvidenceSpan> citations
    ) {}

    @JsonIgnoreProperties(ignoreUnknown = true)
    @JsonNaming(PropertyNamingStrategies.SnakeCaseStrategy.class)
    public record AiSandboxExecutionResult(
            String testId,
            String findingId,
            String projectId,
            boolean reproduced,
            String resultingStatus,
            int exitCode,
            boolean timedOut,
            String sandboxImage,
            List<String> dockerFlags,
            String stdout,
            String stderr,
            int durationMs
    ) {}

    @JsonIgnoreProperties(ignoreUnknown = true)
    @JsonNaming(PropertyNamingStrategies.SnakeCaseStrategy.class)
    public record AiSandboxExecuteResponse(
            AiGeneratedRegressionTest test,
            AiSandboxExecutionResult execution
    ) {}
}
