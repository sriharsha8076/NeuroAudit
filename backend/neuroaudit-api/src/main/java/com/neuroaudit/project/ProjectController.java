package com.neuroaudit.project;

import com.neuroaudit.auth.AuthenticatedUser;
import com.neuroaudit.ingestion.IngestionAndProjectDtos.CreateProjectRequest;
import com.neuroaudit.ingestion.IngestionAndProjectDtos.ProjectFileContentResponse;
import com.neuroaudit.ingestion.IngestionAndProjectDtos.ProjectResponse;
import com.neuroaudit.ingestion.IngestionAndProjectDtos.ProjectServicesResponse;
import com.neuroaudit.ingestion.IngestionAndProjectDtos.UpdateProjectRequest;
import java.util.List;
import java.util.UUID;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PatchMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

/** REST controller for owner-scoped project CRUD and discovered service graphs. */
@RestController
@RequestMapping("/api/projects")
public class ProjectController {

    private final ProjectService projectService;

    public ProjectController(ProjectService projectService) {
        this.projectService = projectService;
    }

    @PostMapping
    public ResponseEntity<ProjectResponse> createProject(
            @AuthenticationPrincipal AuthenticatedUser currentUser,
            @RequestBody CreateProjectRequest request) {
        ProjectResponse created = projectService.createProject(currentUser.getId(), request);
        return ResponseEntity.status(HttpStatus.CREATED).body(created);
    }

    @GetMapping
    public List<ProjectResponse> listProjects(@AuthenticationPrincipal AuthenticatedUser currentUser) {
        return projectService.listUserProjects(currentUser.getId());
    }

    @GetMapping("/{id}")
    public ProjectResponse getProject(
            @AuthenticationPrincipal AuthenticatedUser currentUser,
            @PathVariable UUID id) {
        return projectService.getProject(id, currentUser.getId());
    }

    @PutMapping("/{id}")
    public ProjectResponse updateProject(
            @AuthenticationPrincipal AuthenticatedUser currentUser,
            @PathVariable UUID id,
            @RequestBody UpdateProjectRequest request) {
        return projectService.updateProject(id, currentUser.getId(), request);
    }

    @PatchMapping("/{id}")
    public ProjectResponse patchProject(
            @AuthenticationPrincipal AuthenticatedUser currentUser,
            @PathVariable UUID id,
            @RequestBody UpdateProjectRequest request) {
        return projectService.updateProject(id, currentUser.getId(), request);
    }

    @DeleteMapping("/{id}")
    public ResponseEntity<Void> deleteProject(
            @AuthenticationPrincipal AuthenticatedUser currentUser,
            @PathVariable UUID id) {
        projectService.deleteProject(id, currentUser.getId());
        return ResponseEntity.noContent().build();
    }

    @GetMapping("/{id}/services")
    public ProjectServicesResponse getProjectServices(
            @AuthenticationPrincipal AuthenticatedUser currentUser,
            @PathVariable UUID id) {
        return projectService.listServicesAndDependencies(id, currentUser.getId());
    }

    @GetMapping("/{id}/file-content")
    public ProjectFileContentResponse getProjectFileContent(
            @AuthenticationPrincipal AuthenticatedUser currentUser,
            @PathVariable UUID id,
            @RequestParam("path") String path) {
        return projectService.readProjectFileContent(id, currentUser.getId(), path);
    }
}
