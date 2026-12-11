package com.neuroaudit.reports;

import com.neuroaudit.auth.AuthenticatedUser;
import com.neuroaudit.reports.ReportDtos.AnalysisReportResponse;
import com.neuroaudit.reports.ReportDtos.RagTraceResponse;
import java.util.UUID;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/** REST controller returning project-level semantic health reports and RAG traces. */
@RestController
@RequestMapping("/api/projects")
public class ReportsController {

    private final ReportService reportService;

    public ReportsController(ReportService reportService) {
        this.reportService = reportService;
    }

    @GetMapping("/{id}/report")
    public AnalysisReportResponse getReport(
            @AuthenticationPrincipal AuthenticatedUser currentUser,
            @PathVariable UUID id) {
        return reportService.getProjectReport(id, currentUser.getId());
    }

    @GetMapping("/{id}/rag-trace")
    public RagTraceResponse getRagTrace(
            @AuthenticationPrincipal AuthenticatedUser currentUser,
            @PathVariable UUID id) {
        return reportService.getProjectRagTrace(id, currentUser.getId());
    }
}
