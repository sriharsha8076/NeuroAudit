package com.neuroaudit.reports;

import java.time.Instant;
import java.util.List;
import java.util.Map;
import java.util.UUID;

/** DTOs representing project analysis summary, health reports, and RAG retrieval traces. */
public final class ReportDtos {

    private ReportDtos() {}

    public record ReportSummary(
            int totalServices,
            int totalDependencies,
            int totalFindings,
            int verifiedFindings,
            int suspectedFindings,
            int candidateFindings,
            Map<String, Long> findingsBySeverity,
            Map<String, Long> findingsByCategory,
            List<String> services,
            List<String> warnings
    ) {}

    public record ServiceHealthSummary(
            String name,
            Integer port,
            int inboundDependencies,
            int outboundDependencies,
            int totalFindings,
            int criticalFindings,
            int verifiedFindings,
            String riskLevel
    ) {}

    public record RagRetrievalTraceItem(
            UUID findingId,
            String externalFindingId,
            String title,
            String category,
            String severity,
            String status,
            boolean hasDiagnosis,
            List<String> rewrittenQueries,
            List<String> retrievedChunkIds,
            int validatedCitationsCount,
            List<String> rejectedClaims,
            int injectionAttemptsDetected,
            Double confidence,
            List<String> targetFiles
    ) {}

    public record RagTraceResponse(
            UUID projectId,
            String projectName,
            String jobStatus,
            String currentStage,
            int totalTraces,
            int totalValidatedCitations,
            int totalInjectionsBlocked,
            List<RagRetrievalTraceItem> traces
    ) {}

    public record AnalysisReportResponse(
            UUID reportId,
            UUID projectId,
            String projectName,
            String projectStatus,
            UUID analysisJobId,
            ReportSummary summary,
            int healthScore,
            String riskLevel,
            double verificationRate,
            List<ServiceHealthSummary> serviceBreakdown,
            List<RagRetrievalTraceItem> ragTraces,
            List<String> recommendations,
            Instant createdAt
    ) {}
}
