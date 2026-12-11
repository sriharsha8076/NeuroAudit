package com.neuroaudit.project;

import java.util.List;
import java.util.UUID;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

/** Repository for cross-service dependencies scoped by project. */
public interface DependencyRepository extends JpaRepository<DependencyEntity, UUID> {

    List<DependencyEntity> findByProjectId(UUID projectId);

    @Modifying(clearAutomatically = true, flushAutomatically = true)
    @Query("DELETE FROM DependencyEntity d WHERE d.project.id = :projectId")
    void deleteAllByProjectId(@Param("projectId") UUID projectId);
}
