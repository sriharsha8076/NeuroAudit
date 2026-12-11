package com.neuroaudit.findings;

import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.data.jpa.repository.EntityGraph;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

/** Repository for semantic findings scoped by project. */
public interface FindingRepository extends JpaRepository<FindingEntity, UUID> {

    List<FindingEntity> findByProjectIdOrderByCreatedAtDesc(UUID projectId);

    @EntityGraph(attributePaths = {"project", "project.owner"})
    Optional<FindingEntity> findWithProjectById(UUID id);

    @Modifying(clearAutomatically = true, flushAutomatically = true)
    @Query("DELETE FROM FindingEntity f WHERE f.project.id = :projectId")
    void deleteAllByProjectId(@Param("projectId") UUID projectId);
}
