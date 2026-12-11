package com.neuroaudit.findings;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.neuroaudit.analysis.AiEngineDtos.AiCandidateFinding;
import com.neuroaudit.analysis.AiEngineDtos.AiFindingEvidence;
import com.neuroaudit.common.ApiExceptions.BadRequestException;
import com.neuroaudit.common.ApiExceptions.ResourceNotFoundException;
import com.neuroaudit.common.JsonSupport;
import com.neuroaudit.evidence.EvidenceDto;
import com.neuroaudit.evidence.EvidenceEntity;
import com.neuroaudit.evidence.EvidenceRepository;
import com.neuroaudit.findings.FindingDtos.FindingDetailDto;
import com.neuroaudit.findings.FindingDtos.FindingSummaryDto;
import com.neuroaudit.project.ProjectOwnershipService;
import java.util.List;
import java.util.UUID;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** Owner-scoped read and mapping operations for semantic findings. */
@Service
public class FindingService {

    private final FindingRepository findingRepository;
    private final EvidenceRepository evidenceRepository;
    private final ProjectOwnershipService ownershipService;
    private final ObjectMapper objectMapper;

    public FindingService(
            FindingRepository findingRepository,
            EvidenceRepository evidenceRepository,
            ProjectOwnershipService ownershipService,
            ObjectMapper objectMapper) {
        this.findingRepository = findingRepository;
        this.evidenceRepository = evidenceRepository;
        this.ownershipService = ownershipService;
        this.objectMapper = objectMapper;
    }

    @Transactional(readOnly = true)
    public List<FindingSummaryDto> listProjectFindings(
            UUID projectId,
            UUID userId,
            FindingEntity.Status statusFilter,
            String severityFilter,
            String categoryFilter) {
        ownershipService.requireOwnedProject(projectId, userId);
        return findingRepository.findByProjectIdOrderByCreatedAtDesc(projectId)
                .stream()
                .filter(f -> statusFilter == null || f.getStatus() == statusFilter)
                .filter(f -> severityFilter == null || severityFilter.isBlank()
                        || f.getSeverity().equalsIgnoreCase(severityFilter.trim()))
                .filter(f -> categoryFilter == null || categoryFilter.isBlank()
                        || f.getCategory().equalsIgnoreCase(categoryFilter.trim()))
                .map(f -> FindingSummaryDto.from(f, objectMapper))
                .toList();
    }

    @Transactional(readOnly = true)
    public FindingDetailDto getFindingDetail(UUID findingId, UUID userId) {
        FindingEntity finding = requireOwnedFinding(findingId, userId);
        List<EvidenceDto> evidence = evidenceRepository.findByFindingIdOrderByLineStartAsc(findingId)
                .stream()
                .map(EvidenceDto::from)
                .toList();
        return FindingDetailDto.from(finding, evidence, objectMapper);
    }

    @Transactional(readOnly = true)
    public FindingEntity requireOwnedFinding(UUID findingId, UUID userId) {
        FindingEntity finding = findingRepository
                .findWithProjectById(findingId)
                .orElseThrow(() -> new ResourceNotFoundException("Finding not found: " + findingId));
        ownershipService.assertOwner(finding.getProject(), userId);
        return finding;
    }

    public AiCandidateFinding toCandidateFinding(FindingEntity finding, List<EvidenceEntity> evidenceRows) {
        if (evidenceRows == null || evidenceRows.isEmpty()) {
            throw new BadRequestException("Finding has no grounded evidence records");
        }
        List<AiFindingEvidence> mappedEvidence = evidenceRows.stream()
                .map(ev -> new AiFindingEvidence(
                        ev.getFilePath(),
                        ev.getLineStart(),
                        ev.getLineEnd(),
                        ev.getServiceName(),
                        ev.getRole(),
                        ev.getSourceKind(),
                        ev.getDetail()))
                .toList();
        return new AiCandidateFinding(
                finding.getExternalFindingId(),
                finding.getProject().getId().toString(),
                finding.getStatus().name(),
                finding.getCategory(),
                finding.getSeverity(),
                JsonSupport.readStringList(objectMapper, finding.getServicesJson()),
                finding.getEventName(),
                finding.getTopic(),
                finding.getFieldName(),
                finding.getProducerUnit() != null ? finding.getProducerUnit() : "",
                finding.getConsumerUnit() != null ? finding.getConsumerUnit() : "",
                finding.getScaleFactor(),
                finding.getTitle(),
                finding.getSummary(),
                mappedEvidence);
    }
}
