package com.neuroaudit.project;

import com.neuroaudit.auth.UserEntity;
import com.neuroaudit.common.ApiExceptions.BadRequestException;
import com.neuroaudit.ingestion.ArchiveStorageService;
import com.neuroaudit.ingestion.IngestionAndProjectDtos;
import com.neuroaudit.ingestion.IngestionAndProjectDtos.CreateProjectRequest;
import com.neuroaudit.ingestion.IngestionAndProjectDtos.DependencyDto;
import com.neuroaudit.ingestion.IngestionAndProjectDtos.ProjectResponse;
import com.neuroaudit.ingestion.IngestionAndProjectDtos.ProjectServicesResponse;
import com.neuroaudit.ingestion.IngestionAndProjectDtos.ServiceDto;
import com.neuroaudit.ingestion.IngestionAndProjectDtos.UpdateProjectRequest;
import java.util.List;
import java.util.UUID;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** Business logic for creating, updating, listing, and deleting audited projects. */
@Service
public class ProjectService {

    private final ProjectRepository projectRepository;
    private final ServiceRepository serviceRepository;
    private final DependencyRepository dependencyRepository;
    private final ProjectOwnershipService ownershipService;
    private final ArchiveStorageService archiveStorageService;

    public ProjectService(
            ProjectRepository projectRepository,
            ServiceRepository serviceRepository,
            DependencyRepository dependencyRepository,
            ProjectOwnershipService ownershipService,
            ArchiveStorageService archiveStorageService) {
        this.projectRepository = projectRepository;
        this.serviceRepository = serviceRepository;
        this.dependencyRepository = dependencyRepository;
        this.ownershipService = ownershipService;
        this.archiveStorageService = archiveStorageService;
    }

    @Transactional
    public ProjectResponse createProject(UUID ownerId, CreateProjectRequest req) {
        if (req.name() == null || req.name().isBlank()) {
            throw new BadRequestException("Project name is required");
        }
        ProjectEntity.SourceType sourceType = req.sourceType() != null
                ? req.sourceType()
                : ProjectEntity.SourceType.GITHUB;
        IngestionAndProjectDtos.validateGithubFields(sourceType, req.repoUrl());

        UserEntity owner = ownershipService.requireUser(ownerId);
        ProjectEntity entity = new ProjectEntity();
        entity.setOwner(owner);
        entity.setName(req.name().trim());
        entity.setDescription(req.description());
        entity.setSourceType(sourceType);
        entity.setRepoUrl(req.repoUrl() != null ? req.repoUrl().trim() : null);
        entity.setBranch(req.branch() != null && !req.branch().isBlank() ? req.branch().trim() : null);
        entity.setStatus(ProjectEntity.Status.CREATED);

        return ProjectResponse.from(projectRepository.save(entity));
    }

    @Transactional(readOnly = true)
    public List<ProjectResponse> listUserProjects(UUID ownerId) {
        return projectRepository.findByOwnerIdOrderByCreatedAtDesc(ownerId)
                .stream()
                .map(ProjectResponse::from)
                .toList();
    }

    @Transactional(readOnly = true)
    public ProjectResponse getProject(UUID projectId, UUID ownerId) {
        return ProjectResponse.from(ownershipService.requireOwnedProject(projectId, ownerId));
    }

    @Transactional
    public ProjectResponse updateProject(UUID projectId, UUID ownerId, UpdateProjectRequest req) {
        ProjectEntity entity = ownershipService.requireOwnedProject(projectId, ownerId);
        if (req.name() != null && !req.name().isBlank()) {
            entity.setName(req.name().trim());
        }
        if (req.description() != null) {
            entity.setDescription(req.description());
        }
        if (req.repoUrl() != null) {
            entity.setRepoUrl(req.repoUrl().trim());
        }
        if (req.branch() != null) {
            entity.setBranch(req.branch().trim());
        }
        IngestionAndProjectDtos.validateGithubFields(entity.getSourceType(), entity.getRepoUrl());
        return ProjectResponse.from(projectRepository.save(entity));
    }

    @Transactional
    public void deleteProject(UUID projectId, UUID ownerId) {
        ProjectEntity entity = ownershipService.requireOwnedProject(projectId, ownerId);
        String archivePath = entity.getArchivePath();
        projectRepository.delete(entity);
        archiveStorageService.deleteArchiveIfPresent(archivePath);
    }

    @Transactional(readOnly = true)
    public ProjectServicesResponse listServicesAndDependencies(UUID projectId, UUID ownerId) {
        ownershipService.requireOwnedProject(projectId, ownerId);
        List<ServiceDto> services = serviceRepository.findByProjectIdOrderByNameAsc(projectId)
                .stream()
                .map(ServiceDto::from)
                .toList();
        List<DependencyDto> dependencies = dependencyRepository.findByProjectId(projectId)
                .stream()
                .map(DependencyDto::from)
                .toList();
        return new ProjectServicesResponse(projectId, services, dependencies);
    }
}
