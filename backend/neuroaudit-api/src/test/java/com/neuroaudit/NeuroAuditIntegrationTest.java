package com.neuroaudit;

import static org.assertj.core.api.Assertions.assertThat;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.neuroaudit.analysis.AnalysisDtos.AnalysisStatusResponse;
import com.neuroaudit.auth.AuthDtos.AuthResponse;
import com.neuroaudit.auth.AuthDtos.LoginRequest;
import com.neuroaudit.auth.AuthDtos.RegisterRequest;
import com.neuroaudit.auth.AuthDtos.UserSummary;
import com.neuroaudit.evidence.EvidenceDto;
import com.neuroaudit.findings.FindingDtos.FindingDetailDto;
import com.neuroaudit.findings.FindingDtos.FindingSummaryDto;
import com.neuroaudit.findings.FindingEntity;
import com.neuroaudit.ingestion.IngestionAndProjectDtos.CreateProjectRequest;
import com.neuroaudit.ingestion.IngestionAndProjectDtos.ProjectFileContentResponse;
import com.neuroaudit.ingestion.IngestionAndProjectDtos.ProjectResponse;
import com.neuroaudit.ingestion.IngestionAndProjectDtos.ProjectServicesResponse;
import com.neuroaudit.ingestion.IngestionAndProjectDtos.UpdateProjectRequest;
import com.neuroaudit.project.ProjectEntity;
import com.neuroaudit.reports.ReportDtos.AnalysisReportResponse;
import com.neuroaudit.reports.ReportDtos.RagTraceResponse;
import com.neuroaudit.tests.TestDtos.GeneratedTestResponse;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.time.Duration;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;
import okhttp3.mockwebserver.Dispatcher;
import okhttp3.mockwebserver.MockResponse;
import okhttp3.mockwebserver.MockWebServer;
import okhttp3.mockwebserver.RecordedRequest;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.client.TestRestTemplate;
import org.springframework.core.ParameterizedTypeReference;
import org.springframework.core.io.ByteArrayResource;
import org.springframework.http.HttpEntity;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpMethod;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.util.LinkedMultiValueMap;
import org.springframework.util.MultiValueMap;
import org.testcontainers.containers.PostgreSQLContainer;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;

@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT)
@Testcontainers
class NeuroAuditIntegrationTest {

    @Container
    static final PostgreSQLContainer<?> postgres = new PostgreSQLContainer<>("postgres:16-alpine")
            .withDatabaseName("neuroaudit_test")
            .withUsername("neuroaudit")
            .withPassword("test_password");

    @TempDir
    static Path tempStorageDir;

    static MockWebServer aiEngineMock;
    static final AtomicBoolean failInvestigateWith503 = new AtomicBoolean(false);
    static final AtomicBoolean sandboxReproduces = new AtomicBoolean(true);

    @Autowired
    private TestRestTemplate rest;

    @Autowired
    private ObjectMapper objectMapper;

    @BeforeAll
    static void startMockAiEngine() throws IOException {
        aiEngineMock = new MockWebServer();
        aiEngineMock.setDispatcher(new Dispatcher() {
            @Override
            public MockResponse dispatch(RecordedRequest request) {
                String path = request.getPath();
                if (path == null) {
                    return new MockResponse().setResponseCode(404);
                }
                if (path.startsWith("/project-model/zip")) {
                    String bodyStr = request.getBody().readUtf8();
                    if (!bodyStr.contains("repository.zip")) {
                        return jsonResponse(400, "{\"detail\":\"missing zip file\"}");
                    }
                    return jsonResponse(200, sampleProjectModelJson());
                }
                if (path.startsWith("/project-model/github")) {
                    return jsonResponse(200, sampleProjectModelJson());
                }
                if (path.startsWith("/detect/project-model")) {
                    return jsonResponse(200, sampleDetectionResultJson());
                }
                if (path.startsWith("/rag/index/zip")) {
                    return jsonResponse(200, """
                            {
                              "project_id": "demo-project",
                              "chunks_indexed": 12,
                              "services": ["charging-service", "billing-service"]
                            }
                            """);
                }
                if (path.startsWith("/investigate")) {
                    if (failInvestigateWith503.get()) {
                        return jsonResponse(503, "{\"detail\":\"GEMINI_API_KEY is not configured\"}");
                    }
                    return jsonResponse(200, sampleDiagnosisJson());
                }
                if (path.startsWith("/tests/generate")) {
                    return jsonResponse(200, sampleGeneratedTestJson());
                }
                if (path.startsWith("/tests/execute-zip")) {
                    String bodyStr = request.getBody().readUtf8();
                    if (!bodyStr.contains("finding_json") || !bodyStr.contains("repository.zip")) {
                        return jsonResponse(400, "{\"detail\":\"missing finding_json or zip\"}");
                    }
                    boolean reproduces = sandboxReproduces.get();
                    return jsonResponse(200, sampleSandboxExecuteResponseJson(reproduces));
                }
                return new MockResponse().setResponseCode(404);
            }
        });
        aiEngineMock.start();
    }

    @AfterAll
    static void stopMockAiEngine() throws IOException {
        if (aiEngineMock != null) {
            aiEngineMock.shutdown();
        }
    }

    @DynamicPropertySource
    static void configureProperties(DynamicPropertyRegistry registry) {
        registry.add("spring.datasource.url", postgres::getJdbcUrl);
        registry.add("spring.datasource.username", postgres::getUsername);
        registry.add("spring.datasource.password", postgres::getPassword);
        registry.add("neuroaudit.ai-engine.url", () -> aiEngineMock.url("/").toString());
        registry.add("neuroaudit.storage.dir", () -> tempStorageDir.toAbsolutePath().toString());
        registry.add(
                "neuroaudit.jwt.secret",
                () -> "test_only_256_bit_jwt_secret_key_for_neuroaudit_integration_tests_01");
    }

    @BeforeEach
    void resetToggles() {
        failInvestigateWith503.set(false);
        sandboxReproduces.set(true);
    }

    @Test
    void fullApiFlowAndPerUserAuthorization() throws Exception {
        // 1. Unauthenticated access must be rejected with 401.
        ResponseEntity<String> unauth = rest.getForEntity("/api/projects", String.class);
        assertThat(unauth.getStatusCode()).isEqualTo(HttpStatus.UNAUTHORIZED);

        // 2. Register two distinct users (Alice and Bob) + validate auth failure/conflict paths.
        String suffix = UUID.randomUUID().toString().substring(0, 8);
        String aliceName = "alice_" + suffix;
        String bobName = "bob_" + suffix;

        ResponseEntity<AuthResponse> aliceReg = rest.postForEntity(
                "/api/auth/register",
                new RegisterRequest(aliceName, aliceName + "@neuroaudit.dev", "StrongPass123!"),
                AuthResponse.class);
        assertThat(aliceReg.getStatusCode()).isEqualTo(HttpStatus.CREATED);
        assertThat(aliceReg.getBody()).isNotNull();
        String aliceToken = aliceReg.getBody().accessToken();
        assertThat(aliceToken).isNotBlank();

        ResponseEntity<String> duplicateReg = rest.postForEntity(
                "/api/auth/register",
                new RegisterRequest(aliceName, "other_" + suffix + "@neuroaudit.dev", "StrongPass123!"),
                String.class);
        assertThat(duplicateReg.getStatusCode()).isEqualTo(HttpStatus.CONFLICT);

        ResponseEntity<String> badLogin = rest.postForEntity(
                "/api/auth/login",
                new LoginRequest(aliceName, "WrongPassword999"),
                String.class);
        assertThat(badLogin.getStatusCode()).isEqualTo(HttpStatus.UNAUTHORIZED);

        ResponseEntity<AuthResponse> goodLogin = rest.postForEntity(
                "/api/auth/login",
                new LoginRequest(aliceName + "@neuroaudit.dev", "StrongPass123!"),
                AuthResponse.class);
        assertThat(goodLogin.getStatusCode()).isEqualTo(HttpStatus.OK);
        assertThat(goodLogin.getBody()).isNotNull();

        ResponseEntity<UserSummary> me = rest.exchange(
                "/api/auth/me",
                HttpMethod.GET,
                new HttpEntity<>(bearerHeaders(aliceToken)),
                UserSummary.class);
        assertThat(me.getStatusCode()).isEqualTo(HttpStatus.OK);
        assertThat(me.getBody()).isNotNull();
        assertThat(me.getBody().username()).isEqualTo(aliceName);

        ResponseEntity<AuthResponse> bobReg = rest.postForEntity(
                "/api/auth/register",
                new RegisterRequest(bobName, bobName + "@neuroaudit.dev", "StrongPass123!"),
                AuthResponse.class);
        assertThat(bobReg.getStatusCode()).isEqualTo(HttpStatus.CREATED);
        String bobToken = bobReg.getBody().accessToken();

        // 3. Project CRUD (GITHUB project create, update, list, delete + validation).
        ResponseEntity<String> invalidGithub = rest.exchange(
                "/api/projects",
                HttpMethod.POST,
                new HttpEntity<>(
                        new CreateProjectRequest("Missing URL", "desc", ProjectEntity.SourceType.GITHUB, "", "main"),
                        bearerHeaders(aliceToken)),
                String.class);
        assertThat(invalidGithub.getStatusCode()).isEqualTo(HttpStatus.BAD_REQUEST);

        ResponseEntity<ProjectResponse> githubCreated = rest.exchange(
                "/api/projects",
                HttpMethod.POST,
                new HttpEntity<>(
                        new CreateProjectRequest(
                                "ChargeSphere GitHub",
                                "Baseline repo",
                                ProjectEntity.SourceType.GITHUB,
                                "https://github.com/sriharsha8076/NeuroAudit.git",
                                "bug/unit-mismatch"),
                        bearerHeaders(aliceToken)),
                ProjectResponse.class);
        assertThat(githubCreated.getStatusCode()).isEqualTo(HttpStatus.CREATED);
        UUID githubId = githubCreated.getBody().id();

        ResponseEntity<ProjectResponse> updatedGithub = rest.exchange(
                "/api/projects/" + githubId,
                HttpMethod.PUT,
                new HttpEntity<>(
                        new UpdateProjectRequest("ChargeSphere Updated", "Updated desc", null, "main"),
                        bearerHeaders(aliceToken)),
                ProjectResponse.class);
        assertThat(updatedGithub.getStatusCode()).isEqualTo(HttpStatus.OK);
        assertThat(updatedGithub.getBody().name()).isEqualTo("ChargeSphere Updated");
        assertThat(updatedGithub.getBody().branch()).isEqualTo("main");

        ResponseEntity<Void> deletedGithub = rest.exchange(
                "/api/projects/" + githubId,
                HttpMethod.DELETE,
                new HttpEntity<>(bearerHeaders(aliceToken)),
                Void.class);
        assertThat(deletedGithub.getStatusCode()).isEqualTo(HttpStatus.NO_CONTENT);

        ResponseEntity<String> afterDelete = rest.exchange(
                "/api/projects/" + githubId,
                HttpMethod.GET,
                new HttpEntity<>(bearerHeaders(aliceToken)),
                String.class);
        assertThat(afterDelete.getStatusCode()).isEqualTo(HttpStatus.NOT_FOUND);

        // 4. ZIP upload validation + valid ChargeSphere ZIP upload.
        ResponseEntity<String> badZip = uploadZip(aliceToken, "not_a_zip.txt", "plain text".getBytes(StandardCharsets.UTF_8), "Bad");
        assertThat(badZip.getStatusCode()).isEqualTo(HttpStatus.BAD_REQUEST);

        byte[] sampleZip = buildSampleChargeSphereZip();
        ResponseEntity<ProjectResponse> uploaded = rest.exchange(
                "/api/projects/upload",
                HttpMethod.POST,
                zipUploadEntity(aliceToken, "chargesphere-bug.zip", sampleZip, "ChargeSphere Bug", "Wh vs kWh"),
                ProjectResponse.class);
        assertThat(uploaded.getStatusCode()).isEqualTo(HttpStatus.CREATED);
        ProjectResponse project = uploaded.getBody();
        assertThat(project).isNotNull();
        UUID projectId = project.id();
        assertThat(project.sourceType()).isEqualTo(ProjectEntity.SourceType.ZIP);
        assertThat(project.status()).isEqualTo(ProjectEntity.Status.CREATED);

        // Status before triggering analysis returns NOT_STARTED cleanly.
        ResponseEntity<AnalysisStatusResponse> initialStatus = rest.exchange(
                "/api/projects/" + projectId + "/status",
                HttpMethod.GET,
                new HttpEntity<>(bearerHeaders(aliceToken)),
                AnalysisStatusResponse.class);
        assertThat(initialStatus.getStatusCode()).isEqualTo(HttpStatus.OK);
        assertThat(initialStatus.getBody().currentStage()).isEqualTo("NOT_STARTED");

        // 5. Trigger async analysis (returns 202 Accepted immediately) and poll until COMPLETED.
        ResponseEntity<AnalysisStatusResponse> analyzeResp = rest.exchange(
                "/api/projects/" + projectId + "/analyze",
                HttpMethod.POST,
                new HttpEntity<>(bearerHeaders(aliceToken)),
                AnalysisStatusResponse.class);
        assertThat(analyzeResp.getStatusCode()).isEqualTo(HttpStatus.ACCEPTED);
        assertThat(analyzeResp.getBody()).isNotNull();
        assertThat(analyzeResp.getBody().jobId()).isNotNull();

        AnalysisStatusResponse finalStatus = pollUntilComplete(projectId, aliceToken);
        assertThat(finalStatus.jobStatus()).isEqualTo("COMPLETED");
        assertThat(finalStatus.projectStatus()).isEqualTo("COMPLETED");
        assertThat(finalStatus.totalServices()).isEqualTo(2);
        assertThat(finalStatus.totalFindings()).isEqualTo(1);
        assertThat(finalStatus.warnings()).isEmpty();

        // 6. Services & dependencies persisted from ProjectModel.
        ResponseEntity<ProjectServicesResponse> servicesResp = rest.exchange(
                "/api/projects/" + projectId + "/services",
                HttpMethod.GET,
                new HttpEntity<>(bearerHeaders(aliceToken)),
                ProjectServicesResponse.class);
        assertThat(servicesResp.getStatusCode()).isEqualTo(HttpStatus.OK);
        assertThat(servicesResp.getBody().services()).hasSize(2);
        assertThat(servicesResp.getBody().dependencies()).hasSize(1);
        assertThat(servicesResp.getBody().dependencies().get(0).channelName()).isEqualTo("energy.consumed");

        // 7. Findings, filtering, detail (diagnosis), and line-level evidence.
        ResponseEntity<List<FindingSummaryDto>> findingsResp = rest.exchange(
                "/api/projects/" + projectId + "/findings",
                HttpMethod.GET,
                new HttpEntity<>(bearerHeaders(aliceToken)),
                new ParameterizedTypeReference<>() {});
        assertThat(findingsResp.getStatusCode()).isEqualTo(HttpStatus.OK);
        assertThat(findingsResp.getBody()).hasSize(1);
        FindingSummaryDto summary = findingsResp.getBody().get(0);
        UUID findingId = summary.id();
        assertThat(summary.status()).isEqualTo(FindingEntity.Status.CANDIDATE);
        assertThat(summary.severity()).isEqualTo("CRITICAL");
        assertThat(summary.category()).isEqualTo("UNIT_MISMATCH");
        assertThat(summary.producerUnit()).isEqualTo("Wh");
        assertThat(summary.consumerUnit()).isEqualTo("kWh");
        assertThat(summary.hasDiagnosis()).isTrue();

        ResponseEntity<List<FindingSummaryDto>> verifiedFilter = rest.exchange(
                "/api/projects/" + projectId + "/findings?status=VERIFIED",
                HttpMethod.GET,
                new HttpEntity<>(bearerHeaders(aliceToken)),
                new ParameterizedTypeReference<>() {});
        assertThat(verifiedFilter.getBody()).isEmpty();

        ResponseEntity<FindingDetailDto> detailResp = rest.exchange(
                "/api/findings/" + findingId,
                HttpMethod.GET,
                new HttpEntity<>(bearerHeaders(aliceToken)),
                FindingDetailDto.class);
        assertThat(detailResp.getStatusCode()).isEqualTo(HttpStatus.OK);
        assertThat(detailResp.getBody().diagnosis()).isNotNull();
        assertThat(detailResp.getBody().diagnosis().path("diagnosis").path("confidence").asDouble()).isEqualTo(0.95);
        assertThat(detailResp.getBody().evidence()).hasSize(2);

        ResponseEntity<List<EvidenceDto>> evidenceResp = rest.exchange(
                "/api/findings/" + findingId + "/evidence",
                HttpMethod.GET,
                new HttpEntity<>(bearerHeaders(aliceToken)),
                new ParameterizedTypeReference<>() {});
        assertThat(evidenceResp.getStatusCode()).isEqualTo(HttpStatus.OK);
        assertThat(evidenceResp.getBody()).hasSize(2);
        assertThat(evidenceResp.getBody())
                .extracting(EvidenceDto::filePath)
                .containsExactlyInAnyOrder(
                        "charging-service/src/main/java/ChargingEventProducer.java",
                        "billing-service/src/main/java/BillingService.java");

        // Evidence viewer file-content endpoint returns numbered lines with inline secrets redacted
        // and blocks access to .env or path traversal attempts.
        ResponseEntity<ProjectFileContentResponse> fileContent = rest.exchange(
                "/api/projects/" + projectId
                        + "/file-content?path=charging-service/src/main/java/ChargingEventProducer.java",
                HttpMethod.GET,
                new HttpEntity<>(bearerHeaders(aliceToken)),
                ProjectFileContentResponse.class);
        assertThat(fileContent.getStatusCode()).isEqualTo(HttpStatus.OK);
        assertThat(fileContent.getBody()).isNotNull();
        assertThat(fileContent.getBody().available()).isTrue();
        assertThat(fileContent.getBody().totalLines()).isGreaterThanOrEqualTo(2);
        assertThat(fileContent.getBody().lines().get(1).content()).contains("REDACTED_SECRET");
        assertThat(fileContent.getBody().lines().get(1).content()).doesNotContain("super_secret_demo_key_12345");

        ResponseEntity<String> secretFileBlocked = rest.exchange(
                "/api/projects/" + projectId + "/file-content?path=.env",
                HttpMethod.GET,
                new HttpEntity<>(bearerHeaders(aliceToken)),
                String.class);
        assertThat(secretFileBlocked.getStatusCode()).isEqualTo(HttpStatus.BAD_REQUEST);

        ResponseEntity<String> traversalBlocked = rest.exchange(
                "/api/projects/" + projectId + "/file-content?path=../secret.txt",
                HttpMethod.GET,
                new HttpEntity<>(bearerHeaders(aliceToken)),
                String.class);
        assertThat(traversalBlocked.getStatusCode()).isEqualTo(HttpStatus.BAD_REQUEST);

        // 8. Generate regression test & execute in sandbox -> status transitions CANDIDATE -> VERIFIED.
        ResponseEntity<GeneratedTestResponse> genResp = rest.exchange(
                "/api/findings/" + findingId + "/generate-test",
                HttpMethod.POST,
                new HttpEntity<>(bearerHeaders(aliceToken)),
                GeneratedTestResponse.class);
        assertThat(genResp.getStatusCode()).isEqualTo(HttpStatus.CREATED);
        GeneratedTestResponse generatedTest = genResp.getBody();
        assertThat(generatedTest).isNotNull();
        assertThat(generatedTest.executed()).isFalse();
        assertThat(generatedTest.junitFilename()).isEqualTo("UnitMismatchRegressionTest.java");
        UUID testId = generatedTest.id();

        ResponseEntity<GeneratedTestResponse> execResp = rest.exchange(
                "/api/tests/" + testId + "/execute",
                HttpMethod.POST,
                new HttpEntity<>(bearerHeaders(aliceToken)),
                GeneratedTestResponse.class);
        assertThat(execResp.getStatusCode()).isEqualTo(HttpStatus.OK);
        GeneratedTestResponse executedTest = execResp.getBody();
        assertThat(executedTest).isNotNull();
        assertThat(executedTest.executed()).isTrue();
        assertThat(executedTest.reproduced()).isTrue();
        assertThat(executedTest.resultingStatus()).isEqualTo("VERIFIED");
        assertThat(executedTest.findingStatus()).isEqualTo(FindingEntity.Status.VERIFIED);
        assertThat(executedTest.dockerFlags()).contains("--network=none", "--read-only");

        ResponseEntity<FindingDetailDto> afterVerify = rest.exchange(
                "/api/findings/" + findingId,
                HttpMethod.GET,
                new HttpEntity<>(bearerHeaders(aliceToken)),
                FindingDetailDto.class);
        assertThat(afterVerify.getBody().status()).isEqualTo(FindingEntity.Status.VERIFIED);

        // 9. Report endpoint reflects updated VERIFIED counts and Dashboard v2 health metrics.
        ResponseEntity<AnalysisReportResponse> reportResp = rest.exchange(
                "/api/projects/" + projectId + "/report",
                HttpMethod.GET,
                new HttpEntity<>(bearerHeaders(aliceToken)),
                AnalysisReportResponse.class);
        assertThat(reportResp.getStatusCode()).isEqualTo(HttpStatus.OK);
        assertThat(reportResp.getBody().summary().totalServices()).isEqualTo(2);
        assertThat(reportResp.getBody().summary().totalDependencies()).isEqualTo(1);
        assertThat(reportResp.getBody().summary().totalFindings()).isEqualTo(1);
        assertThat(reportResp.getBody().summary().verifiedFindings()).isEqualTo(1);
        assertThat(reportResp.getBody().summary().candidateFindings()).isEqualTo(0);
        assertThat(reportResp.getBody().healthScore()).isLessThan(100);
        assertThat(reportResp.getBody().riskLevel()).isEqualTo("CRITICAL");
        assertThat(reportResp.getBody().verificationRate()).isEqualTo(1.0);
        assertThat(reportResp.getBody().serviceBreakdown()).hasSize(2);
        assertThat(reportResp.getBody().ragTraces()).hasSize(1);
        assertThat(reportResp.getBody().ragTraces().get(0).validatedCitationsCount()).isEqualTo(5);
        assertThat(reportResp.getBody().recommendations()).isNotEmpty();

        ResponseEntity<RagTraceResponse> traceResp = rest.exchange(
                "/api/projects/" + projectId + "/rag-trace",
                HttpMethod.GET,
                new HttpEntity<>(bearerHeaders(aliceToken)),
                RagTraceResponse.class);
        assertThat(traceResp.getStatusCode()).isEqualTo(HttpStatus.OK);
        assertThat(traceResp.getBody().totalTraces()).isEqualTo(1);
        assertThat(traceResp.getBody().totalValidatedCitations()).isEqualTo(5);
        assertThat(traceResp.getBody().traces().get(0).rewrittenQueries()).isNotEmpty();

        // 10. Strict per-user authorization: Bob cannot list or touch ANY of Alice's resources.
        ResponseEntity<List<ProjectResponse>> bobList = rest.exchange(
                "/api/projects",
                HttpMethod.GET,
                new HttpEntity<>(bearerHeaders(bobToken)),
                new ParameterizedTypeReference<>() {});
        assertThat(bobList.getStatusCode()).isEqualTo(HttpStatus.OK);
        assertThat(bobList.getBody()).isEmpty();

        assertForbidden(HttpMethod.GET, "/api/projects/" + projectId, bobToken, null);
        assertForbidden(
                HttpMethod.PUT,
                "/api/projects/" + projectId,
                bobToken,
                new UpdateProjectRequest("Hijack", null, null, null));
        assertForbidden(HttpMethod.DELETE, "/api/projects/" + projectId, bobToken, null);
        assertForbidden(HttpMethod.POST, "/api/projects/" + projectId + "/analyze", bobToken, null);
        assertForbidden(HttpMethod.GET, "/api/projects/" + projectId + "/status", bobToken, null);
        assertForbidden(HttpMethod.GET, "/api/projects/" + projectId + "/services", bobToken, null);
        assertForbidden(HttpMethod.GET, "/api/projects/" + projectId + "/findings", bobToken, null);
        assertForbidden(HttpMethod.GET, "/api/projects/" + projectId + "/report", bobToken, null);
        assertForbidden(HttpMethod.GET, "/api/projects/" + projectId + "/rag-trace", bobToken, null);
        assertForbidden(
                HttpMethod.GET,
                "/api/projects/" + projectId
                        + "/file-content?path=charging-service/src/main/java/ChargingEventProducer.java",
                bobToken,
                null);
        assertForbidden(HttpMethod.GET, "/api/findings/" + findingId, bobToken, null);
        assertForbidden(HttpMethod.GET, "/api/findings/" + findingId + "/evidence", bobToken, null);
        assertForbidden(HttpMethod.POST, "/api/findings/" + findingId + "/generate-test", bobToken, null);
        assertForbidden(HttpMethod.GET, "/api/findings/" + findingId + "/tests", bobToken, null);
        assertForbidden(HttpMethod.GET, "/api/tests/" + testId, bobToken, null);
        assertForbidden(HttpMethod.POST, "/api/tests/" + testId + "/execute", bobToken, null);

        ResponseEntity<String> bobUploadIntoAlice = rest.exchange(
                "/api/projects/" + projectId + "/upload",
                HttpMethod.POST,
                zipUploadEntity(bobToken, "overwrite.zip", sampleZip, null, null),
                String.class);
        assertThat(bobUploadIntoAlice.getStatusCode()).isEqualTo(HttpStatus.FORBIDDEN);

        // Clean up Alice's project.
        ResponseEntity<Void> cleanup = rest.exchange(
                "/api/projects/" + projectId,
                HttpMethod.DELETE,
                new HttpEntity<>(bearerHeaders(aliceToken)),
                Void.class);
        assertThat(cleanup.getStatusCode()).isEqualTo(HttpStatus.NO_CONTENT);
    }

    @Test
    void analysisGracefullyHandlesUnavailableLlmAndSuspectedSandboxOutcome() throws Exception {
        String suffix = UUID.randomUUID().toString().substring(0, 8);
        ResponseEntity<AuthResponse> reg = rest.postForEntity(
                "/api/auth/register",
                new RegisterRequest("carol_" + suffix, "carol_" + suffix + "@neuroaudit.dev", "StrongPass123!"),
                AuthResponse.class);
        String token = reg.getBody().accessToken();

        failInvestigateWith503.set(true);
        sandboxReproduces.set(false);

        ResponseEntity<ProjectResponse> uploaded = rest.exchange(
                "/api/projects/upload",
                HttpMethod.POST,
                zipUploadEntity(token, "chargesphere-clean.zip", buildSampleChargeSphereZip(), "Clean Test", null),
                ProjectResponse.class);
        UUID projectId = uploaded.getBody().id();

        ResponseEntity<AnalysisStatusResponse> started = rest.exchange(
                "/api/projects/" + projectId + "/analyze",
                HttpMethod.POST,
                new HttpEntity<>(bearerHeaders(token)),
                AnalysisStatusResponse.class);
        assertThat(started.getStatusCode()).isEqualTo(HttpStatus.ACCEPTED);

        AnalysisStatusResponse finalStatus = pollUntilComplete(projectId, token);
        assertThat(finalStatus.jobStatus()).isEqualTo("COMPLETED");
        assertThat(finalStatus.warnings()).anyMatch(w -> w.contains("LLM diagnosis unavailable"));

        ResponseEntity<List<FindingSummaryDto>> findingsResp = rest.exchange(
                "/api/projects/" + projectId + "/findings",
                HttpMethod.GET,
                new HttpEntity<>(bearerHeaders(token)),
                new ParameterizedTypeReference<>() {});
        UUID findingId = findingsResp.getBody().get(0).id();
        assertThat(findingsResp.getBody().get(0).hasDiagnosis()).isFalse();
        assertThat(findingsResp.getBody().get(0).status()).isEqualTo(FindingEntity.Status.CANDIDATE);

        ResponseEntity<GeneratedTestResponse> genResp = rest.exchange(
                "/api/findings/" + findingId + "/generate-test",
                HttpMethod.POST,
                new HttpEntity<>(bearerHeaders(token)),
                GeneratedTestResponse.class);
        UUID testId = genResp.getBody().id();

        ResponseEntity<GeneratedTestResponse> execResp = rest.exchange(
                "/api/tests/" + testId + "/execute",
                HttpMethod.POST,
                new HttpEntity<>(bearerHeaders(token)),
                GeneratedTestResponse.class);
        assertThat(execResp.getStatusCode()).isEqualTo(HttpStatus.OK);
        assertThat(execResp.getBody().reproduced()).isFalse();
        assertThat(execResp.getBody().resultingStatus()).isEqualTo("SUSPECTED");
        assertThat(execResp.getBody().findingStatus()).isEqualTo(FindingEntity.Status.SUSPECTED);

        ResponseEntity<AnalysisReportResponse> report = rest.exchange(
                "/api/projects/" + projectId + "/report",
                HttpMethod.GET,
                new HttpEntity<>(bearerHeaders(token)),
                AnalysisReportResponse.class);
        assertThat(report.getBody().summary().suspectedFindings()).isEqualTo(1);
        assertThat(report.getBody().summary().verifiedFindings()).isEqualTo(0);

        // Re-uploading a ZIP to the existing project and re-running analysis replaces previous rows cleanly.
        ResponseEntity<ProjectResponse> reuploaded = rest.exchange(
                "/api/projects/" + projectId + "/upload",
                HttpMethod.POST,
                zipUploadEntity(token, "chargesphere-v2.zip", buildSampleChargeSphereZip(), null, null),
                ProjectResponse.class);
        assertThat(reuploaded.getStatusCode()).isEqualTo(HttpStatus.OK);
        assertThat(reuploaded.getBody().archiveFilename()).isEqualTo("chargesphere-v2.zip");

        ResponseEntity<AnalysisStatusResponse> rerun = rest.exchange(
                "/api/projects/" + projectId + "/analyze",
                HttpMethod.POST,
                new HttpEntity<>(bearerHeaders(token)),
                AnalysisStatusResponse.class);
        assertThat(rerun.getStatusCode()).isEqualTo(HttpStatus.ACCEPTED);

        AnalysisStatusResponse rerunFinal = pollUntilComplete(projectId, token);
        assertThat(rerunFinal.jobStatus()).isEqualTo("COMPLETED");
        assertThat(rerunFinal.totalServices()).isEqualTo(2);
        assertThat(rerunFinal.totalFindings()).isEqualTo(1);
    }

    private AnalysisStatusResponse pollUntilComplete(UUID projectId, String token) throws InterruptedException {
        long deadline = System.currentTimeMillis() + Duration.ofSeconds(15).toMillis();
        AnalysisStatusResponse latest = null;
        while (System.currentTimeMillis() < deadline) {
            ResponseEntity<AnalysisStatusResponse> resp = rest.exchange(
                    "/api/projects/" + projectId + "/status",
                    HttpMethod.GET,
                    new HttpEntity<>(bearerHeaders(token)),
                    AnalysisStatusResponse.class);
            latest = resp.getBody();
            if (latest != null
                    && ("COMPLETED".equals(latest.jobStatus()) || "FAILED".equals(latest.jobStatus()))) {
                return latest;
            }
            Thread.sleep(100);
        }
        throw new AssertionError("Analysis job did not finish in time. Last status: " + latest);
    }

    private void assertForbidden(HttpMethod method, String path, String token, Object body) {
        HttpHeaders headers = bearerHeaders(token);
        HttpEntity<?> entity = body != null ? new HttpEntity<>(body, headers) : new HttpEntity<>(headers);
        ResponseEntity<String> resp = rest.exchange(path, method, entity, String.class);
        assertThat(resp.getStatusCode())
                .as("Expected 403 Forbidden for %s %s", method, path)
                .isEqualTo(HttpStatus.FORBIDDEN);
        JsonNode json = parseJson(resp.getBody());
        assertThat(json.path("status").asInt()).isEqualTo(403);
    }

    private JsonNode parseJson(String raw) {
        try {
            return objectMapper.readTree(raw);
        } catch (IOException ex) {
            throw new AssertionError("Invalid JSON response: " + raw, ex);
        }
    }

    private ResponseEntity<String> uploadZip(String token, String filename, byte[] bytes, String name) {
        return rest.exchange(
                "/api/projects/upload",
                HttpMethod.POST,
                zipUploadEntity(token, filename, bytes, name, null),
                String.class);
    }

    private static HttpEntity<MultiValueMap<String, Object>> zipUploadEntity(
            String token, String filename, byte[] bytes, String name, String description) {
        ByteArrayResource resource = new ByteArrayResource(bytes) {
            @Override
            public String getFilename() {
                return filename;
            }
        };
        HttpHeaders fileHeaders = new HttpHeaders();
        fileHeaders.setContentType(MediaType.APPLICATION_OCTET_STREAM);

        MultiValueMap<String, Object> body = new LinkedMultiValueMap<>();
        body.add("file", new HttpEntity<>(resource, fileHeaders));
        if (name != null) {
            body.add("name", name);
        }
        if (description != null) {
            body.add("description", description);
        }

        HttpHeaders headers = bearerHeaders(token);
        headers.setContentType(MediaType.MULTIPART_FORM_DATA);
        return new HttpEntity<>(body, headers);
    }

    private static HttpHeaders bearerHeaders(String token) {
        HttpHeaders headers = new HttpHeaders();
        headers.setBearerAuth(token);
        return headers;
    }

    private static byte[] buildSampleChargeSphereZip() throws IOException {
        ByteArrayOutputStream baos = new ByteArrayOutputStream();
        try (ZipOutputStream zos = new ZipOutputStream(baos)) {
            addZipFile(zos, "charging-service/pom.xml", "<project><artifactId>charging-service</artifactId></project>");
            addZipFile(
                    zos,
                    "charging-service/src/main/java/ChargingEventProducer.java",
                    "public class ChargingEventProducer {\n  String apiKey = \"super_secret_demo_key_12345\";\n}");
            addZipFile(zos, ".env", "GEMINI_API_KEY=real_secret_value");
            addZipFile(zos, "billing-service/pom.xml", "<project><artifactId>billing-service</artifactId></project>");
        }
        return baos.toByteArray();
    }

    private static void addZipFile(ZipOutputStream zos, String path, String content) throws IOException {
        zos.putNextEntry(new ZipEntry(path));
        zos.write(content.getBytes(StandardCharsets.UTF_8));
        zos.closeEntry();
    }

    private static MockResponse jsonResponse(int statusCode, String jsonBody) {
        return new MockResponse()
                .setResponseCode(statusCode)
                .addHeader("Content-Type", "application/json")
                .setBody(jsonBody);
    }

    private static String sampleProjectModelJson() {
        return """
                {
                  "project_id": "demo-project",
                  "source_type": "zip",
                  "source_ref": "chargesphere-bug.zip",
                  "services": [
                    {
                      "name": "charging-service",
                      "root_path": "charging-service",
                      "group_id": "com.neuroaudit.demo",
                      "artifact_id": "charging-service",
                      "version": "0.1.0",
                      "port": 8081,
                      "packages": ["com.chargesphere.charging"],
                      "dependencies": ["spring-kafka"],
                      "evidence": []
                    },
                    {
                      "name": "billing-service",
                      "root_path": "billing-service",
                      "group_id": "com.neuroaudit.demo",
                      "artifact_id": "billing-service",
                      "version": "0.1.0",
                      "port": 8082,
                      "packages": ["com.chargesphere.billing"],
                      "dependencies": ["spring-kafka"],
                      "evidence": []
                    }
                  ],
                  "event_links": [
                    {
                      "topic": "energy.consumed",
                      "producer_service": "charging-service",
                      "consumer_service": "billing-service",
                      "producer_event": "EnergyConsumedEvent",
                      "consumer_event": "EnergyConsumedEvent",
                      "evidence": [
                        {
                          "file_path": "charging-service/src/main/java/ChargingEventProducer.java",
                          "line_start": 34,
                          "line_end": 48,
                          "detail": "KafkaTemplate send to energy.consumed"
                        }
                      ]
                    }
                  ],
                  "api_calls": []
                }
                """;
    }

    private static String sampleDetectionResultJson() {
        return """
                {
                  "project_id": "demo-project",
                  "checked_links": 1,
                  "checked_fields": 5,
                  "findings": [
                    {
                      "id": "finding-energy-unit-mismatch",
                      "project_id": "demo-project",
                      "status": "CANDIDATE",
                      "category": "UNIT_MISMATCH",
                      "severity": "CRITICAL",
                      "services": ["charging-service", "billing-service"],
                      "event": "EnergyConsumedEvent",
                      "topic": "energy.consumed",
                      "field": "energy",
                      "producer_unit": "Wh",
                      "consumer_unit": "kWh",
                      "scale_factor": 1000.0,
                      "title": "Semantic unit mismatch on EnergyConsumedEvent.energy (Wh vs kWh)",
                      "summary": "charging-service publishes Wh while billing-service charges it as kWh (1000x overbilling).",
                      "evidence": [
                        {
                          "file_path": "charging-service/src/main/java/ChargingEventProducer.java",
                          "line_start": 38,
                          "line_end": 44,
                          "service": "charging-service",
                          "role": "producer",
                          "source_kind": "constant",
                          "detail": "Emits energy in Wh (25000)"
                        },
                        {
                          "file_path": "billing-service/src/main/java/BillingService.java",
                          "line_start": 29,
                          "line_end": 35,
                          "service": "billing-service",
                          "role": "consumer",
                          "source_kind": "comment",
                          "detail": "Multiplies energy directly as kWh"
                        }
                      ]
                    }
                  ]
                }
                """;
    }

    private static String sampleDiagnosisJson() {
        return """
                {
                  "finding_id": "finding-energy-unit-mismatch",
                  "project_id": "demo-project",
                  "status": "CANDIDATE",
                  "rewritten_queries": ["charging-service Wh emission", "billing-service kWh calculation"],
                  "diagnosis": {
                    "what": {
                      "claim": "charging-service emits energy in Wh while billing-service interprets it as kWh.",
                      "citations": [
                        {
                          "file_path": "charging-service/src/main/java/ChargingEventProducer.java",
                          "line_start": 38,
                          "line_end": 44,
                          "quote": "Wh"
                        }
                      ]
                    },
                    "origin": {
                      "claim": "ChargingEventProducer converts energy to Wh without billing-service unit conversion.",
                      "citations": [
                        {
                          "file_path": "charging-service/src/main/java/ChargingEventProducer.java",
                          "line_start": 38,
                          "line_end": 44
                        }
                      ]
                    },
                    "impact": {
                      "claim": "1000x overbilling on every charging session.",
                      "citations": [
                        {
                          "file_path": "billing-service/src/main/java/BillingService.java",
                          "line_start": 29,
                          "line_end": 35
                        }
                      ]
                    },
                    "why": {
                      "claim": "JSON schema validates numeric types without enforcing unit semantics.",
                      "citations": [
                        {
                          "file_path": "billing-service/src/main/java/BillingService.java",
                          "line_start": 29,
                          "line_end": 35
                        }
                      ]
                    },
                    "fix": {
                      "summary": "Normalize Wh to kWh in billing-service or standardize producer emissions to kWh.",
                      "steps": ["Convert Wh to kWh when unit == Wh"],
                      "target_files": ["billing-service/src/main/java/BillingService.java"],
                      "requires_human_approval": true,
                      "citations": [
                        {
                          "file_path": "billing-service/src/main/java/BillingService.java",
                          "line_start": 29,
                          "line_end": 35
                        }
                      ]
                    },
                    "confidence": 0.95,
                    "claims": []
                  },
                  "validated_citations_count": 5,
                  "rejected_claims": [],
                  "injection_attempts_detected": 0,
                  "retrieved_chunk_ids": ["chunk-1"]
                }
                """;
    }

    private static String sampleGeneratedTestJson() {
        return """
                {
                  "test_id": "test-unit-mismatch-01",
                  "finding_id": "finding-energy-unit-mismatch",
                  "project_id": "demo-project",
                  "language": "java_and_pytest",
                  "junit_filename": "UnitMismatchRegressionTest.java",
                  "junit_code": "class UnitMismatchRegressionTest { }",
                  "contract_test_filename": "test_unit_mismatch_contract.py",
                  "contract_test_code": "def test_unit_mismatch(): assert True",
                  "citations": [
                    {
                      "file_path": "charging-service/src/main/java/ChargingEventProducer.java",
                      "line_start": 38,
                      "line_end": 44,
                      "detail": "Wh emission"
                    }
                  ]
                }
                """;
    }

    private static String sampleSandboxExecuteResponseJson(boolean reproduced) {
        String resultingStatus = reproduced ? "VERIFIED" : "SUSPECTED";
        int exitCode = reproduced ? 0 : 1;
        return """
                {
                  "test": %s,
                  "execution": {
                    "test_id": "test-unit-mismatch-01",
                    "finding_id": "finding-energy-unit-mismatch",
                    "project_id": "demo-project",
                    "reproduced": %s,
                    "resulting_status": "%s",
                    "exit_code": %d,
                    "timed_out": false,
                    "sandbox_image": "neuroaudit-sandbox:latest",
                    "docker_flags": ["--rm", "--network=none", "--read-only", "--cpus", "1.0", "--memory", "512m"],
                    "stdout": "actual_bill=7500.0 expected_bill=7.5",
                    "stderr": "",
                    "duration_ms": 420
                  }
                }
                """.formatted(sampleGeneratedTestJson(), reproduced, resultingStatus, exitCode);
    }
}
