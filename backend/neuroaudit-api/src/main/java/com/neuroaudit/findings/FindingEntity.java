package com.neuroaudit.findings;

import com.neuroaudit.analysis.AnalysisJobEntity;
import com.neuroaudit.project.ProjectEntity;
import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.FetchType;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.JoinColumn;
import jakarta.persistence.ManyToOne;
import jakarta.persistence.PrePersist;
import jakarta.persistence.PreUpdate;
import jakarta.persistence.Table;
import java.time.Instant;
import java.util.UUID;

/** Semantic mismatch finding transitioning along CANDIDATE -> SUSPECTED -> VERIFIED. */
@Entity
@Table(name = "findings")
public class FindingEntity {

    public enum Status {
        CANDIDATE,
        SUSPECTED,
        VERIFIED
    }

    @Id
    @GeneratedValue(strategy = GenerationType.UUID)
    private UUID id;

    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "project_id", nullable = false)
    private ProjectEntity project;

    @ManyToOne(fetch = FetchType.LAZY)
    @JoinColumn(name = "analysis_job_id")
    private AnalysisJobEntity analysisJob;

    @Column(name = "external_finding_id", nullable = false, length = 200)
    private String externalFindingId;

    @Enumerated(EnumType.STRING)
    @Column(nullable = false, length = 30)
    private Status status = Status.CANDIDATE;

    @Column(nullable = false, length = 100)
    private String category;

    @Column(nullable = false, length = 30)
    private String severity;

    @Column(name = "services_json", nullable = false, columnDefinition = "TEXT")
    private String servicesJson = "[]";

    @Column(name = "event_name", nullable = false, length = 255)
    private String eventName;

    @Column(nullable = false, length = 255)
    private String topic;

    @Column(name = "field_name", nullable = false, length = 255)
    private String fieldName;

    @Column(name = "producer_unit", length = 100)
    private String producerUnit;

    @Column(name = "consumer_unit", length = 100)
    private String consumerUnit;

    @Column(name = "scale_factor")
    private Double scaleFactor;

    @Column(nullable = false, length = 500)
    private String title;

    @Column(nullable = false, columnDefinition = "TEXT")
    private String summary;

    @Column(name = "diagnosis_json", columnDefinition = "TEXT")
    private String diagnosisJson;

    @Column(name = "created_at", nullable = false)
    private Instant createdAt;

    @Column(name = "updated_at", nullable = false)
    private Instant updatedAt;

    @PrePersist
    void onCreate() {
        Instant now = Instant.now();
        if (createdAt == null) {
            createdAt = now;
        }
        updatedAt = now;
        if (status == null) {
            status = Status.CANDIDATE;
        }
        if (servicesJson == null) {
            servicesJson = "[]";
        }
    }

    @PreUpdate
    void onUpdate() {
        updatedAt = Instant.now();
    }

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

    public AnalysisJobEntity getAnalysisJob() {
        return analysisJob;
    }

    public void setAnalysisJob(AnalysisJobEntity analysisJob) {
        this.analysisJob = analysisJob;
    }

    public String getExternalFindingId() {
        return externalFindingId;
    }

    public void setExternalFindingId(String externalFindingId) {
        this.externalFindingId = externalFindingId;
    }

    public Status getStatus() {
        return status;
    }

    public void setStatus(Status status) {
        this.status = status;
    }

    public String getCategory() {
        return category;
    }

    public void setCategory(String category) {
        this.category = category;
    }

    public String getSeverity() {
        return severity;
    }

    public void setSeverity(String severity) {
        this.severity = severity;
    }

    public String getServicesJson() {
        return servicesJson;
    }

    public void setServicesJson(String servicesJson) {
        this.servicesJson = servicesJson;
    }

    public String getEventName() {
        return eventName;
    }

    public void setEventName(String eventName) {
        this.eventName = eventName;
    }

    public String getTopic() {
        return topic;
    }

    public void setTopic(String topic) {
        this.topic = topic;
    }

    public String getFieldName() {
        return fieldName;
    }

    public void setFieldName(String fieldName) {
        this.fieldName = fieldName;
    }

    public String getProducerUnit() {
        return producerUnit;
    }

    public void setProducerUnit(String producerUnit) {
        this.producerUnit = producerUnit;
    }

    public String getConsumerUnit() {
        return consumerUnit;
    }

    public void setConsumerUnit(String consumerUnit) {
        this.consumerUnit = consumerUnit;
    }

    public Double getScaleFactor() {
        return scaleFactor;
    }

    public void setScaleFactor(Double scaleFactor) {
        this.scaleFactor = scaleFactor;
    }

    public String getTitle() {
        return title;
    }

    public void setTitle(String title) {
        this.title = title;
    }

    public String getSummary() {
        return summary;
    }

    public void setSummary(String summary) {
        this.summary = summary;
    }

    public String getDiagnosisJson() {
        return diagnosisJson;
    }

    public void setDiagnosisJson(String diagnosisJson) {
        this.diagnosisJson = diagnosisJson;
    }

    public Instant getCreatedAt() {
        return createdAt;
    }

    public void setCreatedAt(Instant createdAt) {
        this.createdAt = createdAt;
    }

    public Instant getUpdatedAt() {
        return updatedAt;
    }

    public void setUpdatedAt(Instant updatedAt) {
        this.updatedAt = updatedAt;
    }
}
