package com.neuroaudit.common;

import java.util.List;
import org.springframework.boot.context.properties.ConfigurationProperties;

/** Application configuration properties bound under the {@code neuroaudit} prefix. */
@ConfigurationProperties(prefix = "neuroaudit")
public record AppProperties(
        JwtProperties jwt,
        StorageProperties storage,
        AiEngineProperties aiEngine,
        CorsProperties cors
) {

    public record JwtProperties(String secret, long expirationMs) {}

    public record StorageProperties(String dir) {}

    public record AiEngineProperties(String url, long timeoutSeconds) {}

    public record CorsProperties(List<String> allowedOrigins) {}
}
