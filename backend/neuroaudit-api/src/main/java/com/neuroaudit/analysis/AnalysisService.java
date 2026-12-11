package com.neuroaudit.analysis;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.neuroaudit.analysis.AnalysisDtos.AnalysisStatusResponse;
import com.neuroaudit.analysis.AnalysisJobService.PendingJobCreated;
import com.neuroaudit.common.ApiExceptions.BadRequestException;
import com.neuroaudit.ingestion.ArchiveStorageService;
import com.neuroaudit.project.ProjectEntity;
import com.neuroaudit.project.ProjectOwnershipService;
import java.util.UUID;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** Coordinates non-blocking project analysis dispatch and status polling. */
@Service
public class AnalysisService {

    private final ProjectOwnershipService ownershipService;
    private final AnalysisJobRepository jobRepository;
    private final AnalysisJobService jobService;
    private final AnalysisJobRunner jobRunner;
    private final ArchiveStorageService storageService;
    private final ObjectMapper objectMapper;

    public AnalysisService(
            ProjectOwnershipService ownershipService,
            AnalysisJobRepository jobRepository,
            AnalysisJobService jobService,
            AnalysisJobRunner jobRunner,
            ArchiveStorageService storageService,
            ObjectMapper objectMapper) {
        this.ownershipService = ownershipService;
        this.jobRepository = jobRepository;
        this.jobService = jobService;
        this.jobRunner = jobRunner;
        this.storageService = storageService;
        this.objectMapper = objectMapper;
    }

    public AnalysisStatusResponse triggerAnalysis(UUID projectId, UUID userId) {
        ProjectEntity project = ownershipService.requireOwnedProject(projectId, userId);
        validateProjectReady(project);

        PendingJobCreated pending = jobService.createPendingJob(projectId);
        // Dispatch after createPendingJob commits so the async worker sees the persisted job row.
        jobRunner.runJobAsync(pending.jobId());
        return pending.statusResponse();
    }

    @Transactional(readOnly = true)
    public AnalysisStatusResponse getAnalysisStatus(UUID projectId, UUID userId) {
        ProjectEntity project = ownershipService.requireOwnedProject(projectId, userId);
        return jobRepository
                .findFirstByProjectIdOrderByCreatedAtDesc(projectId)
                .map(job -> AnalysisStatusResponse.from(job, project, objectMapper))
                .orElseGet(() -> AnalysisStatusResponse.notStarted(project));
    }

    private void validateProjectReady(ProjectEntity project) {
        if (project.getSourceType() == ProjectEntity.SourceType.ZIP) {
            storageService.loadArchiveBytes(project.getArchivePath());
        } else if (project.getRepoUrl() == null || project.getRepoUrl().isBlank()) {
            throw new BadRequestException("GITHUB project has no repository URL configured");
        }
    }
}
