package com.neuroaudit.evidence;

import com.neuroaudit.common.ApiExceptions.ResourceNotFoundException;
import com.neuroaudit.findings.FindingEntity;
import com.neuroaudit.findings.FindingRepository;
import com.neuroaudit.project.ProjectOwnershipService;
import java.util.List;
import java.util.UUID;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** Owner-scoped read operations for finding evidence records. */
@Service
public class EvidenceService {

    private final EvidenceRepository evidenceRepository;
    private final FindingRepository findingRepository;
    private final ProjectOwnershipService ownershipService;

    public EvidenceService(
            EvidenceRepository evidenceRepository,
            FindingRepository findingRepository,
            ProjectOwnershipService ownershipService) {
        this.evidenceRepository = evidenceRepository;
        this.findingRepository = findingRepository;
        this.ownershipService = ownershipService;
    }

    @Transactional(readOnly = true)
    public List<EvidenceDto> listEvidenceForFinding(UUID findingId, UUID userId) {
        FindingEntity finding = findingRepository
                .findWithProjectById(findingId)
                .orElseThrow(() -> new ResourceNotFoundException("Finding not found: " + findingId));
        ownershipService.assertOwner(finding.getProject(), userId);
        return evidenceRepository.findByFindingIdOrderByLineStartAsc(findingId)
                .stream()
                .map(EvidenceDto::from)
                .toList();
    }
}
