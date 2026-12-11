package com.neuroaudit.reports;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.neuroaudit.analysis.AnalysisJobEntity;
import com.neuroaudit.analysis.AnalysisJobRepository;
import com.neuroaudit.common.ApiExceptions.ResourceNotFoundException;
import com.neuroaudit.common.JsonSupport;
import com.neuroaudit.findings.FindingEntity;
import com.neuroaudit.findings.FindingRepository;
import com.neuroaudit.project.DependencyRepository;
import com.neuroaudit.project.ProjectEntity;
import com.neuroaudit.project.ProjectOwnershipService;
import com.neuroaudit.project.ServiceEntity;
import com.neuroaudit.project.ServiceRepository;
import com.neuroaudit.reports.ReportDtos.AnalysisReportResponse;
import com.neuroaudit.reports.ReportDtos.ReportSummary;
import java.time.Instant;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.stream.Collectors;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** Generates, refreshes, and serves project-level semantic audit reports. */
@Service
public class ReportService {

    private static final TypeReference<ReportSummary> REPORT_SUMMARY_TYPE = new TypeReference<>() {};

    private final AnalysisReportRepository reportRepository;
    private final AnalysisJobRepository jobRepository;
    private final ServiceRepository serviceRepository;
    private final DependencyRepository dependencyRepository;
    private final FindingRepository findingRepository;
    private final ProjectOwnershipService ownershipService;
    private final ObjectMapper objectMapper;

    public ReportService(
            AnalysisReportRepository reportRepository,
            AnalysisJobRepository jobRepository,
            ServiceRepository serviceRepository,
            DependencyRepository dependencyRepository,
            FindingRepository findingRepository,
            ProjectOwnershipService ownershipService,
            ObjectMapper objectMapper) {
        this.reportRepository = reportRepository;
        this.jobRepository = jobRepository;
        this.serviceRepository = serviceRepository;
        this.dependencyRepository = dependencyRepository;
        this.findingRepository = findingRepository;
        this.ownershipService = ownershipService;
        this.objectMapper = objectMapper;
    }

    @Transactional
    public AnalysisReportEntity upsertReportSnapshot(
            ProjectEntity project, AnalysisJobEntity job, List<String> warnings) {
        UUID projectId = project.getId();
        List<ServiceEntity> services = serviceRepository.findByProjectIdOrderByNameAsc(projectId);
        int dependencyCount = dependencyRepository.findByProjectId(projectId).size();
        List<FindingEntity> findings = findingRepository.findByProjectIdOrderByCreatedAtDesc(projectId);

        int verified = 0;
        int suspected = 0;
        int candidate = 0;
        for (FindingEntity f : findings) {
            switch (f.getStatus()) {
                case VERIFIED -> verified++;
                case SUSPECTED -> suspected++;
                case CANDIDATE -> candidate++;
            }
        }

        Map<String, Long> bySeverity = findings.stream()
                .collect(Collectors.groupingBy(
                        FindingEntity::getSeverity, LinkedHashMap::new, Collectors.counting()));
        Map<String, Long> byCategory = findings.stream()
                .collect(Collectors.groupingBy(
                        FindingEntity::getCategory, LinkedHashMap::new, Collectors.counting()));
        List<String> serviceNames = services.stream().map(ServiceEntity::getName).toList();

        List<String> effectiveWarnings = warnings != null
                ? warnings
                : (job != null ? JsonSupport.readStringList(objectMapper, job.getWarningsJson()) : List.of());

        ReportSummary summary = new ReportSummary(
                services.size(),
                dependencyCount,
                findings.size(),
                verified,
                suspected,
                candidate,
                bySeverity,
                byCategory,
                serviceNames,
                effectiveWarnings);

        AnalysisReportEntity report = reportRepository
                .findFirstByProjectIdOrderByCreatedAtDesc(projectId)
                .filter(existing -> job != null && existing.getAnalysisJob() != null
                        && existing.getAnalysisJob().getId().equals(job.getId()))
                .orElseGet(AnalysisReportEntity::new);

        report.setProject(project);
        report.setAnalysisJob(job);
        report.setSummaryJson(JsonSupport.writeJson(objectMapper, summary, "{}"));
        report.setCreatedAt(Instant.now());
        return reportRepository.save(report);
    }

    @Transactional
    public void refreshLatestReport(ProjectEntity project) {
        AnalysisJobEntity latestJob = jobRepository
                .findFirstByProjectIdOrderByCreatedAtDesc(project.getId())
                .orElse(null);
        List<String> warnings = latestJob != null
                ? JsonSupport.readStringList(objectMapper, latestJob.getWarningsJson())
                : List.of();
        upsertReportSnapshot(project, latestJob, warnings);
    }

    @Transactional(readOnly = true)
    public AnalysisReportResponse getProjectReport(UUID projectId, UUID userId) {
        ProjectEntity project = ownershipService.requireOwnedProject(projectId, userId);
        AnalysisReportEntity report = reportRepository
                .findFirstByProjectIdOrderByCreatedAtDesc(projectId)
                .orElseThrow(() -> new ResourceNotFoundException(
                        "No analysis report available yet for project: " + projectId));
        ReportSummary summary = JsonSupport.readValue(
                objectMapper,
                report.getSummaryJson(),
                REPORT_SUMMARY_TYPE,
                new ReportSummary(0, 0, 0, 0, 0, 0, Map.of(), Map.of(), List.of(), List.of()));
        return new AnalysisReportResponse(
                report.getId(),
                project.getId(),
                project.getName(),
                project.getStatus().name(),
                report.getAnalysisJob() != null ? report.getAnalysisJob().getId() : null,
                summary,
                report.getCreatedAt());
    }
}
