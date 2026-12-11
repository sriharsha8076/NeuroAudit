package com.neuroaudit.ingestion;

import com.neuroaudit.common.ApiExceptions.BadRequestException;
import com.neuroaudit.project.DependencyEntity;
import com.neuroaudit.project.ProjectEntity;
import com.neuroaudit.project.ServiceEntity;
import java.time.Instant;
import java.util.List;
import java.util.UUID;

/** DTOs for NeuroAudit project creation, updates, service graphs, and uploads. */
public final class IngestionAndProjectDtos {

    private IngestionAndProjectDtos() {}

    public record CreateProjectRequest(
            String name,
            String description,
            ProjectEntity.SourceType sourceType,
            String repoUrl,
            String branch
    ) {}

    public record UpdateProjectRequest(
            String name,
            String description,
            String repoUrl,
            String branch
    ) {}

    public record ProjectResponse(
            UUID id,
            String name,
            String description,
            ProjectEntity.SourceType sourceType,
            String repoUrl,
            String branch,
            String archiveFilename,
            ProjectEntity.Status status,
            Instant createdAt,
            Instant updatedAt
    ) {
        public static ProjectResponse from(ProjectEntity project) {
            return new ProjectResponse(
                    project.getId(),
                    project.getName(),
                    project.getDescription(),
                    project.getSourceType(),
                    project.getRepoUrl(),
                    project.getBranch(),
                    project.getArchiveFilename(),
                    project.getStatus(),
                    project.getCreatedAt(),
                    project.getUpdatedAt());
        }
    }

    public record ServiceDto(
            UUID id,
            String name,
            String rootPath,
            String artifactId,
            Integer port,
            String metadataJson
    ) {
        public static ServiceDto from(ServiceEntity entity) {
            return new ServiceDto(
                    entity.getId(),
                    entity.getName(),
                    entity.getRootPath(),
                    entity.getArtifactId(),
                    entity.getPort(),
                    entity.getMetadataJson());
        }
    }

    public record DependencyDto(
            UUID id,
            String sourceService,
            String targetService,
            String dependencyType,
            String channelName,
            String eventName,
            String evidenceFile,
            Integer evidenceLineStart,
            Integer evidenceLineEnd
    ) {
        public static DependencyDto from(DependencyEntity entity) {
            return new DependencyDto(
                    entity.getId(),
                    entity.getSourceService(),
                    entity.getTargetService(),
                    entity.getDependencyType(),
                    entity.getChannelName(),
                    entity.getEventName(),
                    entity.getEvidenceFile(),
                    entity.getEvidenceLineStart(),
                    entity.getEvidenceLineEnd());
        }
    }

    public record ProjectServicesResponse(
            UUID projectId,
            List<ServiceDto> services,
            List<DependencyDto> dependencies
    ) {}

    public record FileLineDto(
            int lineNumber,
            String content
    ) {}

    public record ProjectFileContentResponse(
            UUID projectId,
            String filePath,
            boolean available,
            int totalLines,
            List<FileLineDto> lines
    ) {}

    public static void validateGithubFields(ProjectEntity.SourceType sourceType, String repoUrl) {
        if (sourceType == ProjectEntity.SourceType.GITHUB && (repoUrl == null || repoUrl.isBlank())) {
            throw new BadRequestException("Repository URL is required for GITHUB source projects");
        }
    }
}
