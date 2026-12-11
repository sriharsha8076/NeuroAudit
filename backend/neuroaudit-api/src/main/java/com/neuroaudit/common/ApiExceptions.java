package com.neuroaudit.common;

import org.springframework.http.HttpStatus;

/** Shared domain exception types mapped to structured HTTP status codes. */
public final class ApiExceptions {

    private ApiExceptions() {}

    public abstract static class ApiException extends RuntimeException {
        private final HttpStatus status;

        protected ApiException(HttpStatus status, String message) {
            super(message);
            this.status = status;
        }

        protected ApiException(HttpStatus status, String message, Throwable cause) {
            super(message, cause);
            this.status = status;
        }

        public HttpStatus getStatus() {
            return status;
        }
    }

    public static class ResourceNotFoundException extends ApiException {
        public ResourceNotFoundException(String message) {
            super(HttpStatus.NOT_FOUND, message);
        }
    }

    public static class ForbiddenException extends ApiException {
        public ForbiddenException(String message) {
            super(HttpStatus.FORBIDDEN, message);
        }
    }

    public static class BadRequestException extends ApiException {
        public BadRequestException(String message) {
            super(HttpStatus.BAD_REQUEST, message);
        }
    }

    public static class ConflictException extends ApiException {
        public ConflictException(String message) {
            super(HttpStatus.CONFLICT, message);
        }
    }

    public static class AiEngineException extends ApiException {
        public AiEngineException(String message, Throwable cause) {
            super(HttpStatus.BAD_GATEWAY, message, cause);
        }

        public AiEngineException(String message) {
            super(HttpStatus.BAD_GATEWAY, message);
        }
    }
}
