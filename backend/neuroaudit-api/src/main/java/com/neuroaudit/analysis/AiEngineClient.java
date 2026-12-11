package com.neuroaudit.analysis;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.neuroaudit.analysis.AiEngineDtos.AiCandidateFinding;
import com.neuroaudit.analysis.AiEngineDtos.AiDetectionResult;
import com.neuroaudit.analysis.AiEngineDtos.AiGenerateTestRequest;
import com.neuroaudit.analysis.AiEngineDtos.AiGeneratedRegressionTest;
import com.neuroaudit.analysis.AiEngineDtos.AiGitHubIngestRequest;
import com.neuroaudit.analysis.AiEngineDtos.AiInvestigateRequest;
import com.neuroaudit.analysis.AiEngineDtos.AiProjectModel;
import com.neuroaudit.analysis.AiEngineDtos.AiProjectModelResult;
import com.neuroaudit.analysis.AiEngineDtos.AiRagIndexResponse;
import com.neuroaudit.analysis.AiEngineDtos.AiSandboxExecuteResponse;
import com.neuroaudit.common.ApiExceptions.AiEngineException;
import com.neuroaudit.common.AppProperties;
import java.net.http.HttpClient;
import java.time.Duration;
import org.springframework.core.io.ByteArrayResource;
import org.springframework.http.HttpEntity;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.http.client.JdkClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.util.LinkedMultiValueMap;
import org.springframework.util.MultiValueMap;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;
import org.springframework.web.client.RestClientResponseException;

/** Internal REST client communicating with the Python FastAPI AI Engine. */
@Component
public class AiEngineClient {

    private final RestClient restClient;
    private final ObjectMapper objectMapper;

    public AiEngineClient(AppProperties properties, ObjectMapper objectMapper) {
        this.objectMapper = objectMapper;
        String baseUrl = normalizeBaseUrl(properties.aiEngine().url());
        long timeoutSeconds = Math.max(5L, properties.aiEngine().timeoutSeconds());

        HttpClient httpClient = HttpClient.newBuilder()
                .version(HttpClient.Version.HTTP_1_1)
                .connectTimeout(Duration.ofSeconds(Math.min(15L, timeoutSeconds)))
                .build();
        JdkClientHttpRequestFactory requestFactory = new JdkClientHttpRequestFactory(httpClient);
        requestFactory.setReadTimeout(Duration.ofSeconds(timeoutSeconds));

        this.restClient = RestClient.builder()
                .baseUrl(baseUrl)
                .requestFactory(requestFactory)
                .build();
    }

    public AiProjectModelResult extractProjectModelFromZip(byte[] zipBytes, String projectId) {
        MultiValueMap<String, Object> body = zipMultipart(zipBytes);
        if (projectId != null && !projectId.isBlank()) {
            body.add("project_id", projectId);
        }
        JsonNode raw = postMultipart("/project-model/zip", body, JsonNode.class);
        return parseProjectModel(raw);
    }

    public AiProjectModelResult extractProjectModelFromGithub(
            String repoUrl, String branch, String projectId) {
        AiGitHubIngestRequest payload = new AiGitHubIngestRequest(repoUrl, branch, projectId);
        JsonNode raw = postJson("/project-model/github", payload, JsonNode.class);
        return parseProjectModel(raw);
    }

    public AiDetectionResult detectFromProjectModel(JsonNode rawProjectModel) {
        return postJson("/detect/project-model", rawProjectModel, AiDetectionResult.class);
    }

    public AiRagIndexResponse indexRagFromZip(byte[] zipBytes, String projectId) {
        MultiValueMap<String, Object> body = zipMultipart(zipBytes);
        body.add("project_id", projectId);
        return postMultipart("/rag/index/zip", body, AiRagIndexResponse.class);
    }

    public JsonNode investigate(String projectId, AiCandidateFinding finding) {
        return postJson("/investigate", new AiInvestigateRequest(projectId, finding), JsonNode.class);
    }

    public AiGeneratedRegressionTest generateTest(AiCandidateFinding finding) {
        return postJson(
                "/tests/generate",
                new AiGenerateTestRequest(finding, null),
                AiGeneratedRegressionTest.class);
    }

    public AiSandboxExecuteResponse executeZipTest(byte[] zipBytes, AiCandidateFinding finding) {
        String findingJson;
        try {
            findingJson = objectMapper.writeValueAsString(finding);
        } catch (JsonProcessingException ex) {
            throw new IllegalStateException("Failed to serialize finding payload for sandbox", ex);
        }
        MultiValueMap<String, Object> body = zipMultipart(zipBytes);
        body.add("finding_json", findingJson);
        return postMultipart("/tests/execute-zip", body, AiSandboxExecuteResponse.class);
    }

    private AiProjectModelResult parseProjectModel(JsonNode raw) {
        if (raw == null) {
            throw new AiEngineException("AI Engine returned an empty ProjectModel response");
        }
        try {
            AiProjectModel model = objectMapper.treeToValue(raw, AiProjectModel.class);
            return new AiProjectModelResult(raw, model);
        } catch (JsonProcessingException ex) {
            throw new AiEngineException("Unable to parse ProjectModel from AI Engine", ex);
        }
    }

    private <T> T postJson(String path, Object payload, Class<T> responseType) {
        try {
            T response = restClient.post()
                    .uri(path)
                    .contentType(MediaType.APPLICATION_JSON)
                    .accept(MediaType.APPLICATION_JSON)
                    .body(payload)
                    .retrieve()
                    .body(responseType);
            if (response == null) {
                throw new AiEngineException("AI Engine returned empty body for " + path);
            }
            return response;
        } catch (RestClientResponseException ex) {
            throw new AiEngineException(
                    "AI Engine error on " + path + " (HTTP " + ex.getStatusCode().value() + ")", ex);
        } catch (RestClientException ex) {
            throw new AiEngineException("Failed to reach AI Engine at " + path, ex);
        }
    }

    private <T> T postMultipart(String path, MultiValueMap<String, Object> body, Class<T> responseType) {
        try {
            T response = restClient.post()
                    .uri(path)
                    .contentType(MediaType.MULTIPART_FORM_DATA)
                    .accept(MediaType.APPLICATION_JSON)
                    .body(body)
                    .retrieve()
                    .body(responseType);
            if (response == null) {
                throw new AiEngineException("AI Engine returned empty body for " + path);
            }
            return response;
        } catch (RestClientResponseException ex) {
            throw new AiEngineException(
                    "AI Engine error on " + path + " (HTTP " + ex.getStatusCode().value() + ")", ex);
        } catch (RestClientException ex) {
            throw new AiEngineException("Failed to reach AI Engine at " + path, ex);
        }
    }

    private static MultiValueMap<String, Object> zipMultipart(byte[] zipBytes) {
        ByteArrayResource resource = new ByteArrayResource(zipBytes) {
            @Override
            public String getFilename() {
                return "repository.zip";
            }
        };
        HttpHeaders fileHeaders = new HttpHeaders();
        fileHeaders.setContentType(MediaType.APPLICATION_OCTET_STREAM);

        MultiValueMap<String, Object> form = new LinkedMultiValueMap<>();
        form.add("file", new HttpEntity<>(resource, fileHeaders));
        return form;
    }

    private static String normalizeBaseUrl(String rawUrl) {
        if (rawUrl == null || rawUrl.isBlank()) {
            return "http://localhost:8000";
        }
        String trimmed = rawUrl.trim();
        while (trimmed.endsWith("/")) {
            trimmed = trimmed.substring(0, trimmed.length() - 1);
        }
        return trimmed;
    }
}
