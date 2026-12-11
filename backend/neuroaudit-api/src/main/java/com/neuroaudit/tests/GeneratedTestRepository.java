package com.neuroaudit.tests;

import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.data.jpa.repository.EntityGraph;
import org.springframework.data.jpa.repository.JpaRepository;

/** Repository for generated regression tests and sandbox execution results. */
public interface GeneratedTestRepository extends JpaRepository<GeneratedTestEntity, UUID> {

    List<GeneratedTestEntity> findByFindingIdOrderByCreatedAtDesc(UUID findingId);

    @EntityGraph(attributePaths = {"finding", "finding.project", "finding.project.owner"})
    Optional<GeneratedTestEntity> findWithProjectById(UUID id);
}
