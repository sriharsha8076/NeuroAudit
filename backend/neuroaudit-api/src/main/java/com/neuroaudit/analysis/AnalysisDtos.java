package com.neuroaudit.analysis;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.neuroaudit.common.JsonSupport;
import com.neuroaudit.project.ProjectEntity;
import java.time.Instant;
import java.util.List;
import java.util.UUID;

/** DTOs representing asynchronous analysis job status and progress stages. */
public final class AnalysisDtos {

    private AnalysisDtos() {}

    public record AnalysisStatusResponse(
            UUID jobId,
            UUID projectId,
            String projectStatus,
            String jobStatus,
            String currentStage,
            int totalServices,
            int totalFindings,
            List<String> warnings,
            String errorMessage,
            Instant startedAt,
            Instant completedAt,
            Instant createdAt
    ) {
        public static AnalysisStatusResponse from(
                AnalysisJobEntity job, ProjectEntity project, ObjectMapper mapper) {
            return new AnalysisStatusResponse(
                    job.getId(),
                    project.getId(),
                    project.getStatus().name(),
                    job.getStatus().name(),
                    job.getCurrentStage(),
                    job.getTotalServices(),
                    job.getTotalFindings(),
                    JsonSupport.readStringList(mapper, job.getWarningsJson()),
                    job.getErrorMessage(),
                    job.getStartedAt(),
                    job.getCompletedAt(),
                    job.getCreatedAt());
        }

        public static AnalysisStatusResponse notStarted(ProjectEntity project) {
            return new AnalysisStatusResponse(
                    null,
                    project.getId(),
                    project.getStatus().name(),
                    "NONE",
                    "NOT_STARTED",
                    0,
                    0,
                    List.of(),
                    null,
                    null,
                    null,
                    project.getCreatedAt());
        }
    }
}
