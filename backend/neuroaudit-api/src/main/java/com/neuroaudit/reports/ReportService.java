package com.neuroaudit.reports;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.neuroaudit.analysis.AnalysisJobEntity;
import com.neuroaudit.analysis.AnalysisJobRepository;
import com.neuroaudit.common.ApiExceptions.ResourceNotFoundException;
import com.neuroaudit.common.JsonSupport;
import com.neuroaudit.findings.FindingEntity;
import com.neuroaudit.findings.FindingRepository;
import com.neuroaudit.project.DependencyEntity;
import com.neuroaudit.project.DependencyRepository;
import com.neuroaudit.project.ProjectEntity;
import com.neuroaudit.project.ProjectOwnershipService;
import com.neuroaudit.project.ServiceEntity;
import com.neuroaudit.project.ServiceRepository;
import com.neuroaudit.reports.ReportDtos.AnalysisReportResponse;
import com.neuroaudit.reports.ReportDtos.RagRetrievalTraceItem;
import com.neuroaudit.reports.ReportDtos.RagTraceResponse;
import com.neuroaudit.reports.ReportDtos.ReportSummary;
import com.neuroaudit.reports.ReportDtos.ServiceHealthSummary;
import java.time.Instant;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.stream.Collectors;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** Generates, refreshes, and serves project-level semantic health reports and RAG traces. */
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

        List<ServiceEntity> services = serviceRepository.findByProjectIdOrderByNameAsc(projectId);
        List<DependencyEntity> deps = dependencyRepository.findByProjectId(projectId);
        List<FindingEntity> findings = findingRepository.findByProjectIdOrderByCreatedAtDesc(projectId);

        int healthScore = computeHealthScore(findings);
        String riskLevel = computeRiskLevel(findings, healthScore);
        double verificationRate = summary.totalFindings() == 0
                ? 1.0
                : (double) (summary.verifiedFindings() + summary.suspectedFindings()) / summary.totalFindings();
        List<ServiceHealthSummary> serviceBreakdown = buildServiceBreakdown(services, deps, findings);
        List<RagRetrievalTraceItem> ragTraces = findings.stream().map(this::extractRagTrace).toList();
        List<String> recommendations = buildRecommendations(findings, ragTraces);

        return new AnalysisReportResponse(
                report.getId(),
                project.getId(),
                project.getName(),
                project.getStatus().name(),
                report.getAnalysisJob() != null ? report.getAnalysisJob().getId() : null,
                summary,
                healthScore,
                riskLevel,
                Math.round(verificationRate * 1000.0) / 1000.0,
                serviceBreakdown,
                ragTraces,
                recommendations,
                report.getCreatedAt());
    }

    @Transactional(readOnly = true)
    public RagTraceResponse getProjectRagTrace(UUID projectId, UUID userId) {
        ProjectEntity project = ownershipService.requireOwnedProject(projectId, userId);
        AnalysisJobEntity latestJob = jobRepository
                .findFirstByProjectIdOrderByCreatedAtDesc(projectId)
                .orElse(null);
        List<FindingEntity> findings = findingRepository.findByProjectIdOrderByCreatedAtDesc(projectId);
        List<RagRetrievalTraceItem> traces = findings.stream().map(this::extractRagTrace).toList();
        int totalCitations = traces.stream().mapToInt(RagRetrievalTraceItem::validatedCitationsCount).sum();
        int totalInjections = traces.stream().mapToInt(RagRetrievalTraceItem::injectionAttemptsDetected).sum();

        return new RagTraceResponse(
                project.getId(),
                project.getName(),
                latestJob != null ? latestJob.getStatus().name() : "NONE",
                latestJob != null ? latestJob.getCurrentStage() : "NOT_STARTED",
                traces.size(),
                totalCitations,
                totalInjections,
                traces);
    }

    private RagRetrievalTraceItem extractRagTrace(FindingEntity entity) {
        JsonNode root = JsonSupport.readJsonNode(objectMapper, entity.getDiagnosisJson());
        boolean hasDiag = root != null && !root.isNull() && !root.isMissingNode();
        if (!hasDiag) {
            return new RagRetrievalTraceItem(
                    entity.getId(),
                    entity.getExternalFindingId(),
                    entity.getTitle(),
                    entity.getCategory(),
                    entity.getSeverity(),
                    entity.getStatus().name(),
                    false,
                    List.of(),
                    List.of(),
                    0,
                    List.of(),
                    0,
                    null,
                    List.of());
        }
        List<String> queries = readTextArray(root.path("rewritten_queries"));
        List<String> chunkIds = readTextArray(root.path("retrieved_chunk_ids"));
        int citationsCount = root.path("validated_citations_count").asInt(0);
        List<String> rejected = readTextArray(root.path("rejected_claims"));
        int injections = root.path("injection_attempts_detected").asInt(0);
        JsonNode confNode = root.path("diagnosis").path("confidence");
        Double confidence = confNode.isNumber() ? confNode.asDouble() : null;
        List<String> targetFiles = readTextArray(root.path("diagnosis").path("fix").path("target_files"));

        return new RagRetrievalTraceItem(
                entity.getId(),
                entity.getExternalFindingId(),
                entity.getTitle(),
                entity.getCategory(),
                entity.getSeverity(),
                entity.getStatus().name(),
                true,
                queries,
                chunkIds,
                citationsCount,
                rejected,
                injections,
                confidence,
                targetFiles);
    }

    private List<ServiceHealthSummary> buildServiceBreakdown(
            List<ServiceEntity> services,
            List<DependencyEntity> dependencies,
            List<FindingEntity> findings) {
        List<ServiceHealthSummary> rows = new ArrayList<>(services.size());
        for (ServiceEntity svc : services) {
            String svcName = svc.getName();
            int inbound = (int) dependencies.stream()
                    .filter(d -> svcName.equals(d.getTargetService()))
                    .count();
            int outbound = (int) dependencies.stream()
                    .filter(d -> svcName.equals(d.getSourceService()))
                    .count();
            List<FindingEntity> svcFindings = findings.stream()
                    .filter(f -> JsonSupport.readStringList(objectMapper, f.getServicesJson()).contains(svcName))
                    .toList();
            int crit = (int) svcFindings.stream()
                    .filter(f -> "CRITICAL".equalsIgnoreCase(f.getSeverity()))
                    .count();
            int ver = (int) svcFindings.stream()
                    .filter(f -> f.getStatus() == FindingEntity.Status.VERIFIED)
                    .count();
            String svcRisk = computeRiskLevel(svcFindings, computeHealthScore(svcFindings));
            rows.add(new ServiceHealthSummary(
                    svcName,
                    svc.getPort(),
                    inbound,
                    outbound,
                    svcFindings.size(),
                    crit,
                    ver,
                    svcRisk));
        }
        return rows;
    }

    private static int computeHealthScore(List<FindingEntity> findings) {
        if (findings.isEmpty()) {
            return 100;
        }
        int penalty = 0;
        for (FindingEntity f : findings) {
            int base = switch (f.getSeverity() != null ? f.getSeverity().toUpperCase() : "MEDIUM") {
                case "CRITICAL" -> 30;
                case "HIGH" -> 20;
                case "MEDIUM" -> 10;
                default -> 5;
            };
            if (f.getStatus() == FindingEntity.Status.VERIFIED) {
                base += 10;
            }
            penalty += base;
        }
        return Math.max(0, 100 - penalty);
    }

    private static String computeRiskLevel(List<FindingEntity> findings, int score) {
        if (findings.isEmpty()) {
            return "HEALTHY";
        }
        boolean hasCritical = findings.stream()
                .anyMatch(f -> "CRITICAL".equalsIgnoreCase(f.getSeverity()));
        if (hasCritical || score <= 40) {
            return "CRITICAL";
        }
        boolean hasHigh = findings.stream()
                .anyMatch(f -> "HIGH".equalsIgnoreCase(f.getSeverity()));
        if (hasHigh || score <= 70) {
            return "HIGH";
        }
        return score < 95 ? "MODERATE" : "LOW";
    }

    private static List<String> buildRecommendations(
            List<FindingEntity> findings, List<RagRetrievalTraceItem> traces) {
        if (findings.isEmpty()) {
            return List.of("All analyzed cross-service semantic checks passed without issues.");
        }
        List<String> out = new ArrayList<>();
        Map<UUID, RagRetrievalTraceItem> byId = traces.stream()
                .collect(Collectors.toMap(RagRetrievalTraceItem::findingId, t -> t, (a, b) -> a));
        for (FindingEntity f : findings) {
            RagRetrievalTraceItem trace = byId.get(f.getId());
            if (trace != null && trace.hasDiagnosis()) {
                String hint = trace.targetFiles().isEmpty()
                        ? f.getTitle()
                        : f.getTitle() + " (review " + String.join(", ", trace.targetFiles()) + ")";
                out.add("[" + f.getStatus().name() + " / " + f.getSeverity() + "] " + hint + " — requires human approval.");
            } else {
                out.add("[" + f.getStatus().name() + " / " + f.getSeverity() + "] Investigate "
                        + f.getTopic() + "." + f.getFieldName() + " (" + f.getTitle() + ").");
            }
        }
        return out;
    }

    private static List<String> readTextArray(JsonNode node) {
        if (node == null || !node.isArray()) {
            return List.of();
        }
        List<String> out = new ArrayList<>(node.size());
        for (JsonNode item : node) {
            if (item != null && !item.isNull()) {
                out.add(item.asText());
            }
        }
        return out;
    }
}
