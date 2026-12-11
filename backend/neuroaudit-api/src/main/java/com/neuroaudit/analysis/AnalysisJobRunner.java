package com.neuroaudit.analysis;

import com.fasterxml.jackson.databind.JsonNode;
import com.neuroaudit.analysis.AiEngineDtos.AiDetectionResult;
import com.neuroaudit.analysis.AiEngineDtos.AiProjectModelResult;
import com.neuroaudit.analysis.AnalysisJobService.JobExecutionContext;
import com.neuroaudit.analysis.AnalysisJobService.PersistedFindingRef;
import com.neuroaudit.common.ApiExceptions.AiEngineException;
import com.neuroaudit.ingestion.ArchiveStorageService;
import com.neuroaudit.project.ProjectEntity;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.scheduling.annotation.Async;
import org.springframework.stereotype.Service;

/** Executes project analysis asynchronously off the HTTP request thread. */
@Service
public class AnalysisJobRunner {

    private static final Logger log = LoggerFactory.getLogger(AnalysisJobRunner.class);

    private final AnalysisJobService jobService;
    private final ArchiveStorageService storageService;
    private final AiEngineClient aiEngineClient;

    public AnalysisJobRunner(
            AnalysisJobService jobService,
            ArchiveStorageService storageService,
            AiEngineClient aiEngineClient) {
        this.jobService = jobService;
        this.storageService = storageService;
        this.aiEngineClient = aiEngineClient;
    }

    @Async("analysisTaskExecutor")
    public void runJobAsync(UUID jobId) {
        List<String> warnings = new ArrayList<>();
        JobExecutionContext ctx = null;
        try {
            ctx = jobService.markRunning(jobId);
            String projectIdStr = ctx.projectId().toString();

            byte[] zipBytes = null;
            AiProjectModelResult modelResult;
            if (ctx.sourceType() == ProjectEntity.SourceType.ZIP) {
                zipBytes = storageService.loadArchiveBytes(ctx.archivePath());
                modelResult = aiEngineClient.extractProjectModelFromZip(zipBytes, projectIdStr);
            } else {
                modelResult = aiEngineClient.extractProjectModelFromGithub(
                        ctx.repoUrl(), ctx.branch(), projectIdStr);
            }

            jobService.saveServicesAndDependencies(ctx.projectId(), jobId, modelResult.model());

            AiDetectionResult detection = aiEngineClient.detectFromProjectModel(modelResult.rawJson());
            List<PersistedFindingRef> findings =
                    jobService.saveCandidateFindings(ctx.projectId(), jobId, detection);

            boolean ragIndexed = false;
            if (zipBytes != null) {
                try {
                    aiEngineClient.indexRagFromZip(zipBytes, projectIdStr);
                    ragIndexed = true;
                } catch (AiEngineException ex) {
                    warnings.add("RAG indexing skipped: " + ex.getMessage());
                }
            } else {
                warnings.add("RAG ZIP indexing skipped for remote GITHUB project source.");
            }

            jobService.updateStage(jobId, "INVESTIGATING");
            if (!findings.isEmpty() && ragIndexed) {
                for (PersistedFindingRef ref : findings) {
                    try {
                        JsonNode diagnosis = aiEngineClient.investigate(projectIdStr, ref.candidate());
                        jobService.attachDiagnosis(ref.findingId(), diagnosis);
                    } catch (AiEngineException ex) {
                        warnings.add("LLM diagnosis unavailable for "
                                + ref.candidate().id() + ": " + ex.getMessage());
                    }
                }
            }

            jobService.updateStage(jobId, "GENERATING_REPORT");
            jobService.completeJob(ctx.projectId(), jobId, warnings);
        } catch (Exception ex) {
            log.warn("Analysis job {} failed: {}", jobId, ex.getMessage());
            UUID projectId = ctx != null ? ctx.projectId() : null;
            if (projectId != null) {
                jobService.failJob(projectId, jobId, ex.getMessage(), warnings);
            }
        }
    }
}
