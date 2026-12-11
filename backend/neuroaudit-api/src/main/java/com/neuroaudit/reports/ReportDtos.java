package com.neuroaudit.reports;

import java.time.Instant;
import java.util.List;
import java.util.Map;
import java.util.UUID;

/** DTOs representing project analysis summary reports. */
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

    public record AnalysisReportResponse(
            UUID reportId,
            UUID projectId,
            String projectName,
            String projectStatus,
            UUID analysisJobId,
            ReportSummary summary,
            Instant createdAt
    ) {}
}
