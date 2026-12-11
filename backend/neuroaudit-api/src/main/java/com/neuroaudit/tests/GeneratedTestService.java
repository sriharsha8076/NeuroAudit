package com.neuroaudit.tests;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.neuroaudit.analysis.AiEngineClient;
import com.neuroaudit.analysis.AiEngineDtos.AiCandidateFinding;
import com.neuroaudit.analysis.AiEngineDtos.AiGeneratedRegressionTest;
import com.neuroaudit.analysis.AiEngineDtos.AiSandboxExecuteResponse;
import com.neuroaudit.analysis.AiEngineDtos.AiSandboxExecutionResult;
import com.neuroaudit.common.ApiExceptions.ResourceNotFoundException;
import com.neuroaudit.common.JsonSupport;
import com.neuroaudit.evidence.EvidenceEntity;
import com.neuroaudit.evidence.EvidenceRepository;
import com.neuroaudit.findings.FindingEntity;
import com.neuroaudit.findings.FindingRepository;
import com.neuroaudit.findings.FindingService;
import com.neuroaudit.ingestion.ArchiveStorageService;
import com.neuroaudit.project.ProjectEntity;
import com.neuroaudit.project.ProjectOwnershipService;
import com.neuroaudit.reports.ReportService;
import com.neuroaudit.tests.TestDtos.GeneratedTestResponse;
import java.time.Instant;
import java.util.List;
import java.util.UUID;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** Manages regression test generation and sandboxed verification transitions. */
@Service
public class GeneratedTestService {

    private final GeneratedTestRepository testRepository;
    private final FindingRepository findingRepository;
    private final EvidenceRepository evidenceRepository;
    private final FindingService findingService;
    private final ProjectOwnershipService ownershipService;
    private final ArchiveStorageService archiveStorageService;
    private final AiEngineClient aiEngineClient;
    private final ReportService reportService;
    private final ObjectMapper objectMapper;

    public GeneratedTestService(
            GeneratedTestRepository testRepository,
            FindingRepository findingRepository,
            EvidenceRepository evidenceRepository,
            FindingService findingService,
            ProjectOwnershipService ownershipService,
            ArchiveStorageService archiveStorageService,
            AiEngineClient aiEngineClient,
            ReportService reportService,
            ObjectMapper objectMapper) {
        this.testRepository = testRepository;
        this.findingRepository = findingRepository;
        this.evidenceRepository = evidenceRepository;
        this.findingService = findingService;
        this.ownershipService = ownershipService;
        this.archiveStorageService = archiveStorageService;
        this.aiEngineClient = aiEngineClient;
        this.reportService = reportService;
        this.objectMapper = objectMapper;
    }

    @Transactional
    public GeneratedTestResponse generateTestForFinding(UUID findingId, UUID userId) {
        FindingEntity finding = findingService.requireOwnedFinding(findingId, userId);
        List<EvidenceEntity> evidence = evidenceRepository.findByFindingIdOrderByLineStartAsc(findingId);
        AiCandidateFinding candidate = findingService.toCandidateFinding(finding, evidence);

        AiGeneratedRegressionTest generated = aiEngineClient.generateTest(candidate);

        GeneratedTestEntity entity = new GeneratedTestEntity();
        entity.setFinding(finding);
        entity.setExternalTestId(generated.testId());
        entity.setLanguage(generated.language() != null ? generated.language() : "java_and_pytest");
        entity.setJunitFilename(generated.junitFilename());
        entity.setJunitCode(generated.junitCode());
        entity.setContractTestFilename(generated.contractTestFilename());
        entity.setContractTestCode(generated.contractTestCode());
        entity.setCitationsJson(JsonSupport.writeJson(objectMapper, generated.citations(), "[]"));
        entity.setExecuted(false);

        GeneratedTestEntity saved = testRepository.save(entity);
        return GeneratedTestResponse.from(saved, finding.getStatus(), objectMapper);
    }

    @Transactional(readOnly = true)
    public List<GeneratedTestResponse> listTestsForFinding(UUID findingId, UUID userId) {
        FindingEntity finding = findingService.requireOwnedFinding(findingId, userId);
        return testRepository.findByFindingIdOrderByCreatedAtDesc(findingId)
                .stream()
                .map(t -> GeneratedTestResponse.from(t, finding.getStatus(), objectMapper))
                .toList();
    }

    @Transactional(readOnly = true)
    public GeneratedTestResponse getTest(UUID testId, UUID userId) {
        GeneratedTestEntity test = testRepository
                .findWithProjectById(testId)
                .orElseThrow(() -> new ResourceNotFoundException("Generated test not found: " + testId));
        FindingEntity finding = test.getFinding();
        ownershipService.assertOwner(finding.getProject(), userId);
        return GeneratedTestResponse.from(test, finding.getStatus(), objectMapper);
    }

    @Transactional
    public GeneratedTestResponse executeTestInSandbox(UUID testId, UUID userId) {
        GeneratedTestEntity test = testRepository
                .findWithProjectById(testId)
                .orElseThrow(() -> new ResourceNotFoundException("Generated test not found: " + testId));
        FindingEntity finding = test.getFinding();
        ProjectEntity project = finding.getProject();
        ownershipService.assertOwner(project, userId);

        byte[] zipBytes = archiveStorageService.loadArchiveBytes(project.getArchivePath());
        List<EvidenceEntity> evidence = evidenceRepository.findByFindingIdOrderByLineStartAsc(finding.getId());
        AiCandidateFinding candidate = findingService.toCandidateFinding(finding, evidence);

        AiSandboxExecuteResponse response = aiEngineClient.executeZipTest(zipBytes, candidate);
        AiSandboxExecutionResult exec = response.execution();

        test.setExecuted(true);
        test.setReproduced(exec.reproduced());
        test.setResultingStatus(exec.resultingStatus());
        test.setExitCode(exec.exitCode());
        test.setTimedOut(exec.timedOut());
        test.setSandboxImage(exec.sandboxImage());
        test.setDockerFlagsJson(JsonSupport.writeJson(objectMapper, exec.dockerFlags(), "[]"));
        test.setStdout(exec.stdout());
        test.setStderr(exec.stderr());
        test.setDurationMs(exec.durationMs());
        test.setExecutedAt(Instant.now());

        // Finding status ladder: CANDIDATE -> VERIFIED only if sandbox test reproduces the issue, else SUSPECTED.
        FindingEntity.Status nextStatus = exec.reproduced()
                ? FindingEntity.Status.VERIFIED
                : FindingEntity.Status.SUSPECTED;
        finding.setStatus(nextStatus);
        findingRepository.save(finding);

        GeneratedTestEntity saved = testRepository.save(test);
        reportService.refreshLatestReport(project);

        return GeneratedTestResponse.from(saved, nextStatus, objectMapper);
    }
}
