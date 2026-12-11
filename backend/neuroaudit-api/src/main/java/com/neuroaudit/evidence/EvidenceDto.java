package com.neuroaudit.evidence;

import java.util.UUID;

/** API representation of line-level source evidence supporting a finding. */
public record EvidenceDto(
        UUID id,
        UUID findingId,
        String filePath,
        int lineStart,
        int lineEnd,
        String serviceName,
        String role,
        String sourceKind,
        String detail
) {
    public static EvidenceDto from(EvidenceEntity entity) {
        return new EvidenceDto(
                entity.getId(),
                entity.getFinding().getId(),
                entity.getFilePath(),
                entity.getLineStart(),
                entity.getLineEnd(),
                entity.getServiceName(),
                entity.getRole(),
                entity.getSourceKind(),
                entity.getDetail());
    }
}
