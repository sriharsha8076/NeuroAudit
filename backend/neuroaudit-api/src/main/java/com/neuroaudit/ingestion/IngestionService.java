package com.neuroaudit.ingestion;

import com.neuroaudit.auth.UserEntity;
import com.neuroaudit.ingestion.ArchiveStorageService.StoredArchive;
import com.neuroaudit.ingestion.IngestionAndProjectDtos.ProjectResponse;
import com.neuroaudit.project.ProjectEntity;
import com.neuroaudit.project.ProjectOwnershipService;
import com.neuroaudit.project.ProjectRepository;
import java.util.UUID;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.multipart.MultipartFile;

/** Orchestrates multipart ZIP ingestion and creates or updates ZIP-backed projects. */
@Service
public class IngestionService {

    private final ProjectRepository projectRepository;
    private final ProjectOwnershipService ownershipService;
    private final ArchiveStorageService storageService;

    public IngestionService(
            ProjectRepository projectRepository,
            ProjectOwnershipService ownershipService,
            ArchiveStorageService storageService) {
        this.projectRepository = projectRepository;
        this.ownershipService = ownershipService;
        this.storageService = storageService;
    }

    @Transactional
    public ProjectResponse uploadNewProject(
            UUID userId,
            MultipartFile file,
            String name,
            String description) {
        UserEntity owner = ownershipService.requireUser(userId);
        ProjectEntity project = new ProjectEntity();
        project.setOwner(owner);
        project.setSourceType(ProjectEntity.SourceType.ZIP);
        project.setStatus(ProjectEntity.Status.CREATED);
        project.setDescription(description);
        project.setName(resolveProjectName(name, file != null ? file.getOriginalFilename() : null));
        ProjectEntity persisted = projectRepository.save(project);

        StoredArchive archive = storageService.storeZipArchive(owner.getId(), persisted.getId(), file);
        persisted.setArchiveFilename(archive.filename());
        persisted.setArchivePath(archive.storagePath());
        return ProjectResponse.from(projectRepository.save(persisted));
    }

    @Transactional
    public ProjectResponse attachArchiveToProject(UUID projectId, UUID userId, MultipartFile file) {
        ProjectEntity project = ownershipService.requireOwnedProject(projectId, userId);
        StoredArchive archive = storageService.storeZipArchive(userId, project.getId(), file);
        project.setSourceType(ProjectEntity.SourceType.ZIP);
        project.setArchiveFilename(archive.filename());
        project.setArchivePath(archive.storagePath());
        return ProjectResponse.from(projectRepository.save(project));
    }

    private static String resolveProjectName(String requestedName, String filename) {
        if (requestedName != null && !requestedName.isBlank()) {
            return requestedName.trim();
        }
        if (filename != null && !filename.isBlank()) {
            String stripped = filename.replaceAll("\\.zip$", "").trim();
            if (!stripped.isEmpty()) {
                return stripped;
            }
        }
        return "Uploaded Microservice Project";
    }
}
