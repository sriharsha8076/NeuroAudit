package com.neuroaudit.tests;

import com.neuroaudit.auth.AuthenticatedUser;
import com.neuroaudit.tests.TestDtos.GeneratedTestResponse;
import java.util.List;
import java.util.UUID;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/** REST endpoints for generating and sandbox-executing verification tests. */
@RestController
@RequestMapping("/api")
public class GeneratedTestsController {

    private final GeneratedTestService testService;

    public GeneratedTestsController(GeneratedTestService testService) {
        this.testService = testService;
    }

    @PostMapping("/findings/{id}/generate-test")
    public ResponseEntity<GeneratedTestResponse> generateTest(
            @AuthenticationPrincipal AuthenticatedUser currentUser,
            @PathVariable UUID id) {
        GeneratedTestResponse created = testService.generateTestForFinding(id, currentUser.getId());
        return ResponseEntity.status(HttpStatus.CREATED).body(created);
    }

    @GetMapping("/findings/{id}/tests")
    public List<GeneratedTestResponse> listTestsForFinding(
            @AuthenticationPrincipal AuthenticatedUser currentUser,
            @PathVariable UUID id) {
        return testService.listTestsForFinding(id, currentUser.getId());
    }

    @GetMapping("/tests/{id}")
    public GeneratedTestResponse getTest(
            @AuthenticationPrincipal AuthenticatedUser currentUser,
            @PathVariable UUID id) {
        return testService.getTest(id, currentUser.getId());
    }

    @PostMapping("/tests/{id}/execute")
    public GeneratedTestResponse executeTest(
            @AuthenticationPrincipal AuthenticatedUser currentUser,
            @PathVariable UUID id) {
        return testService.executeTestInSandbox(id, currentUser.getId());
    }
}
