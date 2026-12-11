package com.neuroaudit.analysis;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.neuroaudit.analysis.AiEngineDtos.AiCandidateFinding;
import com.neuroaudit.analysis.AiEngineDtos.AiDetectionResult;
import com.neuroaudit.analysis.AiEngineDtos.AiEventLinkInfo;
import com.neuroaudit.analysis.AiEngineDtos.AiEvidenceSpan;
import com.neuroaudit.analysis.AiEngineDtos.AiFindingEvidence;
import com.neuroaudit.analysis.AiEngineDtos.AiProjectModel;
import com.neuroaudit.analysis.AiEngineDtos.AiServiceApiCallInfo;
import com.neuroaudit.analysis.AiEngineDtos.AiServiceInfo;
import com.neuroaudit.common.ApiExceptions.ConflictException;
import com.neuroaudit.common.ApiExceptions.ResourceNotFoundException;
import com.neuroaudit.common.JsonSupport;
import com.neuroaudit.evidence.EvidenceEntity;
import com.neuroaudit.evidence.EvidenceRepository;
import com.neuroaudit.findings.FindingEntity;
import com.neuroaudit.findings.FindingRepository;
import com.neuroaudit.project.DependencyEntity;
import com.neuroaudit.project.DependencyRepository;
import com.neuroaudit.project.ProjectEntity;
import com.neuroaudit.project.ProjectRepository;
import com.neuroaudit.project.ServiceEntity;
import com.neuroaudit.project.ServiceRepository;
import com.neuroaudit.reports.ReportService;
import java.time.Instant;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** Transactional persistence boundaries for asynchronous analysis job state transitions. */
@Service
public class AnalysisJobService {

    public record PendingJobCreated(
            UUID jobId,
            AnalysisDtos.AnalysisStatusResponse statusResponse
    ) {}

    public record JobExecutionContext(
            UUID jobId,
            UUID projectId,
            ProjectEntity.SourceType sourceType,
            String repoUrl,
            String branch,
            String archivePath
    ) {}

    public record PersistedFindingRef(
            UUID findingId,
            AiCandidateFinding candidate
    ) {}

    private final AnalysisJobRepository jobRepository;
    private final ProjectRepository projectRepository;
    private final ServiceRepository serviceRepository;
    private final DependencyRepository dependencyRepository;
    private final FindingRepository findingRepository;
    private final EvidenceRepository evidenceRepository;
    private final ReportService reportService;
    private final ObjectMapper objectMapper;

    public AnalysisJobService(
            AnalysisJobRepository jobRepository,
            ProjectRepository projectRepository,
            ServiceRepository serviceRepository,
            DependencyRepository dependencyRepository,
            FindingRepository findingRepository,
            EvidenceRepository evidenceRepository,
            ReportService reportService,
            ObjectMapper objectMapper) {
        this.jobRepository = jobRepository;
        this.projectRepository = projectRepository;
        this.serviceRepository = serviceRepository;
        this.dependencyRepository = dependencyRepository;
        this.findingRepository = findingRepository;
        this.evidenceRepository = evidenceRepository;
        this.reportService = reportService;
        this.objectMapper = objectMapper;
    }

    @Transactional
    public PendingJobCreated createPendingJob(UUID projectId) {
        ProjectEntity project = projectRepository
                .findById(projectId)
                .orElseThrow(() -> new ResourceNotFoundException("Project not found: " + projectId));
        if (jobRepository.existsByProjectIdAndStatusIn(
                projectId, List.of(AnalysisJobEntity.Status.PENDING, AnalysisJobEntity.Status.RUNNING))) {
            throw new ConflictException("An analysis job is already running for this project");
        }

        AnalysisJobEntity job = new AnalysisJobEntity();
        job.setProject(project);
        job.setStatus(AnalysisJobEntity.Status.PENDING);
        job.setCurrentStage("QUEUED");

        project.setStatus(ProjectEntity.Status.PENDING);
        ProjectEntity savedProject = projectRepository.save(project);
        AnalysisJobEntity savedJob = jobRepository.save(job);
        return new PendingJobCreated(
                savedJob.getId(),
                AnalysisDtos.AnalysisStatusResponse.from(savedJob, savedProject, objectMapper));
    }

    @Transactional
    public JobExecutionContext markRunning(UUID jobId) {
        AnalysisJobEntity job = jobRepository
                .findById(jobId)
                .orElseThrow(() -> new ResourceNotFoundException("Analysis job not found: " + jobId));
        ProjectEntity project = job.getProject();

        job.setStatus(AnalysisJobEntity.Status.RUNNING);
        job.setCurrentStage("EXTRACTING_MODEL");
        job.setStartedAt(Instant.now());
        jobRepository.save(job);

        project.setStatus(ProjectEntity.Status.RUNNING);
        projectRepository.save(project);

        return new JobExecutionContext(
                job.getId(),
                project.getId(),
                project.getSourceType(),
                project.getRepoUrl(),
                project.getBranch(),
                project.getArchivePath());
    }

    @Transactional
    public void updateStage(UUID jobId, String stage) {
        AnalysisJobEntity job = jobRepository
                .findById(jobId)
                .orElseThrow(() -> new ResourceNotFoundException("Analysis job not found: " + jobId));
        job.setCurrentStage(stage);
        jobRepository.save(job);
    }

    @Transactional
    public int saveServicesAndDependencies(UUID projectId, UUID jobId, AiProjectModel model) {
        ProjectEntity project = projectRepository
                .findById(projectId)
                .orElseThrow(() -> new ResourceNotFoundException("Project not found: " + projectId));

        dependencyRepository.deleteAllByProjectId(projectId);
        serviceRepository.deleteAllByProjectId(projectId);

        List<ServiceEntity> servicesToSave = new ArrayList<>();
        if (model.services() != null) {
            for (AiServiceInfo info : model.services()) {
                ServiceEntity se = new ServiceEntity();
                se.setProject(project);
                se.setName(info.name());
                se.setRootPath(info.rootPath() != null ? info.rootPath() : ".");
                se.setArtifactId(info.artifactId());
                se.setPort(info.port());

                Map<String, Object> metadata = new LinkedHashMap<>();
                metadata.put("groupId", info.groupId());
                metadata.put("version", info.version());
                metadata.put("packages", info.packages() != null ? info.packages() : List.of());
                metadata.put("dependencies", info.dependencies() != null ? info.dependencies() : List.of());
                se.setMetadataJson(JsonSupport.writeJson(objectMapper, metadata, "{}"));
                servicesToSave.add(se);
            }
        }
        serviceRepository.saveAll(servicesToSave);

        List<DependencyEntity> depsToSave = new ArrayList<>();
        if (model.eventLinks() != null) {
            for (AiEventLinkInfo link : model.eventLinks()) {
                DependencyEntity dep = new DependencyEntity();
                dep.setProject(project);
                dep.setSourceService(link.producerService());
                dep.setTargetService(link.consumerService());
                dep.setDependencyType("KAFKA");
                dep.setChannelName(link.topic());
                dep.setEventName(link.producerEvent() != null ? link.producerEvent() : link.consumerEvent());
                if (link.evidence() != null && !link.evidence().isEmpty()) {
                    AiEvidenceSpan span = link.evidence().get(0);
                    dep.setEvidenceFile(span.filePath());
                    dep.setEvidenceLineStart(span.lineStart());
                    dep.setEvidenceLineEnd(span.lineEnd());
                }
                depsToSave.add(dep);
            }
        }
        if (model.apiCalls() != null) {
            for (AiServiceApiCallInfo call : model.apiCalls()) {
                DependencyEntity dep = new DependencyEntity();
                dep.setProject(project);
                dep.setSourceService(call.sourceService());
                dep.setTargetService(call.targetService() != null ? call.targetService() : "external");
                dep.setDependencyType(call.clientKind());
                dep.setChannelName(call.targetExpression());
                if (call.evidence() != null) {
                    dep.setEvidenceFile(call.evidence().filePath());
                    dep.setEvidenceLineStart(call.evidence().lineStart());
                    dep.setEvidenceLineEnd(call.evidence().lineEnd());
                }
                depsToSave.add(dep);
            }
        }
        dependencyRepository.saveAll(depsToSave);

        AnalysisJobEntity job = jobRepository
                .findById(jobId)
                .orElseThrow(() -> new ResourceNotFoundException("Analysis job not found: " + jobId));
        job.setTotalServices(servicesToSave.size());
        job.setCurrentStage("DETECTING");
        jobRepository.save(job);
        return servicesToSave.size();
    }

    @Transactional
    public List<PersistedFindingRef> saveCandidateFindings(
            UUID projectId, UUID jobId, AiDetectionResult detection) {
        ProjectEntity project = projectRepository
                .findById(projectId)
                .orElseThrow(() -> new ResourceNotFoundException("Project not found: " + projectId));
        AnalysisJobEntity job = jobRepository
                .findById(jobId)
                .orElseThrow(() -> new ResourceNotFoundException("Analysis job not found: " + jobId));

        findingRepository.deleteAllByProjectId(projectId);

        List<PersistedFindingRef> persisted = new ArrayList<>();
        if (detection.findings() != null) {
            for (AiCandidateFinding cf : detection.findings()) {
                FindingEntity entity = new FindingEntity();
                entity.setProject(project);
                entity.setAnalysisJob(job);
                entity.setExternalFindingId(cf.id());
                entity.setStatus(FindingEntity.Status.CANDIDATE);
                entity.setCategory(cf.category());
                entity.setSeverity(cf.severity());
                entity.setServicesJson(JsonSupport.writeJson(
                        objectMapper, cf.services() != null ? cf.services() : List.of(), "[]"));
                entity.setEventName(cf.event());
                entity.setTopic(cf.topic());
                entity.setFieldName(cf.field());
                entity.setProducerUnit(cf.producerUnit());
                entity.setConsumerUnit(cf.consumerUnit());
                entity.setScaleFactor(cf.scaleFactor());
                entity.setTitle(cf.title());
                entity.setSummary(cf.summary());

                FindingEntity savedFinding = findingRepository.save(entity);
                List<EvidenceEntity> evidenceToSave = new ArrayList<>();
                if (cf.evidence() != null) {
                    for (AiFindingEvidence ev : cf.evidence()) {
                        EvidenceEntity ee = new EvidenceEntity();
                        ee.setFinding(savedFinding);
                        ee.setFilePath(ev.filePath());
                        ee.setLineStart(ev.lineStart());
                        ee.setLineEnd(ev.lineEnd());
                        ee.setServiceName(ev.service());
                        ee.setRole(ev.role());
                        ee.setSourceKind(ev.sourceKind());
                        ee.setDetail(ev.detail());
                        evidenceToSave.add(ee);
                    }
                }
                evidenceRepository.saveAll(evidenceToSave);
                persisted.add(new PersistedFindingRef(savedFinding.getId(), cf));
            }
        }

        job.setTotalFindings(persisted.size());
        job.setCurrentStage("INDEXING_RAG");
        jobRepository.save(job);
        return persisted;
    }

    @Transactional
    public void attachDiagnosis(UUID findingId, JsonNode diagnosis) {
        FindingEntity finding = findingRepository
                .findById(findingId)
                .orElseThrow(() -> new ResourceNotFoundException("Finding not found: " + findingId));
        finding.setDiagnosisJson(JsonSupport.writeJson(objectMapper, diagnosis, null));
        findingRepository.save(finding);
    }

    @Transactional
    public void completeJob(UUID projectId, UUID jobId, List<String> warnings) {
        ProjectEntity project = projectRepository
                .findById(projectId)
                .orElseThrow(() -> new ResourceNotFoundException("Project not found: " + projectId));
        AnalysisJobEntity job = jobRepository
                .findById(jobId)
                .orElseThrow(() -> new ResourceNotFoundException("Analysis job not found: " + jobId));

        job.setWarningsJson(JsonSupport.writeJson(objectMapper, warnings, "[]"));
        job.setStatus(AnalysisJobEntity.Status.COMPLETED);
        job.setCurrentStage("COMPLETED");
        job.setCompletedAt(Instant.now());
        jobRepository.save(job);

        project.setStatus(ProjectEntity.Status.COMPLETED);
        projectRepository.save(project);

        reportService.upsertReportSnapshot(project, job, warnings);
    }

    @Transactional
    public void failJob(UUID projectId, UUID jobId, String errorMessage, List<String> warnings) {
        ProjectEntity project = projectRepository.findById(projectId).orElse(null);
        AnalysisJobEntity job = jobRepository.findById(jobId).orElse(null);

        if (job != null) {
            job.setStatus(AnalysisJobEntity.Status.FAILED);
            job.setCurrentStage("FAILED");
            job.setErrorMessage(errorMessage);
            job.setWarningsJson(JsonSupport.writeJson(objectMapper, warnings, "[]"));
            job.setCompletedAt(Instant.now());
            jobRepository.save(job);
        }
        if (project != null) {
            project.setStatus(ProjectEntity.Status.FAILED);
            projectRepository.save(project);
        }
    }
}
