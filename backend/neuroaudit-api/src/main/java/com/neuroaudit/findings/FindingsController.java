package com.neuroaudit.findings;

import com.neuroaudit.auth.AuthenticatedUser;
import com.neuroaudit.findings.FindingDtos.FindingDetailDto;
import com.neuroaudit.findings.FindingDtos.FindingSummaryDto;
import java.util.List;
import java.util.UUID;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

/** REST controller exposing project-scoped and individual semantic findings. */
@RestController
@RequestMapping("/api")
public class FindingsController {

    private final FindingService findingService;

    public FindingsController(FindingService findingService) {
        this.findingService = findingService;
    }

    @GetMapping("/projects/{id}/findings")
    public List<FindingSummaryDto> listProjectFindings(
            @AuthenticationPrincipal AuthenticatedUser currentUser,
            @PathVariable UUID id,
            @RequestParam(required = false) FindingEntity.Status status,
            @RequestParam(required = false) String severity,
            @RequestParam(required = false) String category) {
        return findingService.listProjectFindings(id, currentUser.getId(), status, severity, category);
    }

    @GetMapping("/findings/{id}")
    public FindingDetailDto getFinding(
            @AuthenticationPrincipal AuthenticatedUser currentUser,
            @PathVariable UUID id) {
        return findingService.getFindingDetail(id, currentUser.getId());
    }
}
