package com.neuroaudit.project;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.FetchType;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.JoinColumn;
import jakarta.persistence.ManyToOne;
import jakarta.persistence.Table;
import java.util.UUID;

/** Extracted cross-service dependency link (Kafka topic or HTTP call). */
@Entity
@Table(name = "dependencies")
public class DependencyEntity {

    @Id
    @GeneratedValue(strategy = GenerationType.UUID)
    private UUID id;

    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "project_id", nullable = false)
    private ProjectEntity project;

    @Column(name = "source_service", nullable = false, length = 200)
    private String sourceService;

    @Column(name = "target_service", nullable = false, length = 200)
    private String targetService;

    @Column(name = "dependency_type", nullable = false, length = 50)
    private String dependencyType;

    @Column(name = "channel_name", length = 255)
    private String channelName;

    @Column(name = "event_name", length = 255)
    private String eventName;

    @Column(name = "evidence_file", length = 500)
    private String evidenceFile;

    @Column(name = "evidence_line_start")
    private Integer evidenceLineStart;

    @Column(name = "evidence_line_end")
    private Integer evidenceLineEnd;

    public UUID getId() {
        return id;
    }

    public void setId(UUID id) {
        this.id = id;
    }

    public ProjectEntity getProject() {
        return project;
    }

    public void setProject(ProjectEntity project) {
        this.project = project;
    }

    public String getSourceService() {
        return sourceService;
    }

    public void setSourceService(String sourceService) {
        this.sourceService = sourceService;
    }

    public String getTargetService() {
        return targetService;
    }

    public void setTargetService(String targetService) {
        this.targetService = targetService;
    }

    public String getDependencyType() {
        return dependencyType;
    }

    public void setDependencyType(String dependencyType) {
        this.dependencyType = dependencyType;
    }

    public String getChannelName() {
        return channelName;
    }

    public void setChannelName(String channelName) {
        this.channelName = channelName;
    }

    public String getEventName() {
        return eventName;
    }

    public void setEventName(String eventName) {
        this.eventName = eventName;
    }

    public String getEvidenceFile() {
        return evidenceFile;
    }

    public void setEvidenceFile(String evidenceFile) {
        this.evidenceFile = evidenceFile;
    }

    public Integer getEvidenceLineStart() {
        return evidenceLineStart;
    }

    public void setEvidenceLineStart(Integer evidenceLineStart) {
        this.evidenceLineStart = evidenceLineStart;
    }

    public Integer getEvidenceLineEnd() {
        return evidenceLineEnd;
    }

    public void setEvidenceLineEnd(Integer evidenceLineEnd) {
        this.evidenceLineEnd = evidenceLineEnd;
    }
}
