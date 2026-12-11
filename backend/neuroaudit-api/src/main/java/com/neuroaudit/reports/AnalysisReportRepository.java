package com.neuroaudit.reports;

import java.util.Optional;
import java.util.UUID;
import org.springframework.data.jpa.repository.JpaRepository;

/** Repository for project analysis reports. */
public interface AnalysisReportRepository extends JpaRepository<AnalysisReportEntity, UUID> {

    Optional<AnalysisReportEntity> findFirstByProjectIdOrderByCreatedAtDesc(UUID projectId);
}
