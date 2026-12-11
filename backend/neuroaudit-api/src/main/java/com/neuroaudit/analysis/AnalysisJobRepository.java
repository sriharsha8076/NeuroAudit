package com.neuroaudit.analysis;

import java.util.Collection;
import java.util.Optional;
import java.util.UUID;
import org.springframework.data.jpa.repository.JpaRepository;

/** Repository for asynchronous project analysis jobs. */
public interface AnalysisJobRepository extends JpaRepository<AnalysisJobEntity, UUID> {

    Optional<AnalysisJobEntity> findFirstByProjectIdOrderByCreatedAtDesc(UUID projectId);

    boolean existsByProjectIdAndStatusIn(UUID projectId, Collection<AnalysisJobEntity.Status> statuses);
}
