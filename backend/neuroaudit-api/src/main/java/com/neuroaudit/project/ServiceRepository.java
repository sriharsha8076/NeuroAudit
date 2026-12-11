package com.neuroaudit.project;

import java.util.List;
import java.util.UUID;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

/** Repository for extracted microservice modules scoped by project. */
public interface ServiceRepository extends JpaRepository<ServiceEntity, UUID> {

    List<ServiceEntity> findByProjectIdOrderByNameAsc(UUID projectId);

    @Modifying(clearAutomatically = true, flushAutomatically = true)
    @Query("DELETE FROM ServiceEntity s WHERE s.project.id = :projectId")
    void deleteAllByProjectId(@Param("projectId") UUID projectId);
}
