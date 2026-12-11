package com.neuroaudit.analysis;

import com.neuroaudit.analysis.AnalysisDtos.AnalysisStatusResponse;
import com.neuroaudit.auth.AuthenticatedUser;
import java.util.UUID;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/** REST controller for triggering asynchronous project analysis and polling job status. */
@RestController
@RequestMapping("/api/projects")
public class AnalysisController {

    private final AnalysisService analysisService;

    public AnalysisController(AnalysisService analysisService) {
        this.analysisService = analysisService;
    }

    @PostMapping("/{id}/analyze")
    public ResponseEntity<AnalysisStatusResponse> analyzeProject(
            @AuthenticationPrincipal AuthenticatedUser currentUser,
            @PathVariable UUID id) {
        AnalysisStatusResponse accepted = analysisService.triggerAnalysis(id, currentUser.getId());
        return ResponseEntity.status(HttpStatus.ACCEPTED).body(accepted);
    }

    @GetMapping("/{id}/status")
    public AnalysisStatusResponse getAnalysisStatus(
            @AuthenticationPrincipal AuthenticatedUser currentUser,
            @PathVariable UUID id) {
        return analysisService.getAnalysisStatus(id, currentUser.getId());
    }
}
