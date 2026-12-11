package com.neuroaudit.project;

import com.neuroaudit.auth.UserEntity;
import com.neuroaudit.auth.UserRepository;
import com.neuroaudit.common.ApiExceptions.ForbiddenException;
import com.neuroaudit.common.ApiExceptions.ResourceNotFoundException;
import java.util.UUID;
import org.springframework.stereotype.Service;

/** Central per-user ownership guard ensuring multi-tenant isolation across all resources. */
@Service
public class ProjectOwnershipService {

    private final ProjectRepository projectRepository;
    private final UserRepository userRepository;

    public ProjectOwnershipService(ProjectRepository projectRepository, UserRepository userRepository) {
        this.projectRepository = projectRepository;
        this.userRepository = userRepository;
    }

    public ProjectEntity requireOwnedProject(UUID projectId, UUID userId) {
        ProjectEntity project = projectRepository
                .findById(projectId)
                .orElseThrow(() -> new ResourceNotFoundException("Project not found: " + projectId));
        assertOwner(project, userId);
        return project;
    }

    public void assertOwner(ProjectEntity project, UUID userId) {
        if (!project.getOwner().getId().equals(userId)) {
            throw new ForbiddenException("You do not have permission to access this project");
        }
    }

    public UserEntity requireUser(UUID userId) {
        return userRepository
                .findById(userId)
                .orElseThrow(() -> new ResourceNotFoundException("User not found: " + userId));
    }
}
