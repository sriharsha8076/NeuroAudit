package com.neuroaudit.evidence;

import java.util.List;
import java.util.UUID;
import org.springframework.data.jpa.repository.JpaRepository;

/** Repository for line-level evidence items attached to findings. */
public interface EvidenceRepository extends JpaRepository<EvidenceEntity, UUID> {

    List<EvidenceEntity> findByFindingIdOrderByLineStartAsc(UUID findingId);
}
