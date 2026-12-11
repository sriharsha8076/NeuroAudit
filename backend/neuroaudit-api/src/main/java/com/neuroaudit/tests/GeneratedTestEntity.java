package com.neuroaudit.tests;

import com.neuroaudit.findings.FindingEntity;
import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.FetchType;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.JoinColumn;
import jakarta.persistence.ManyToOne;
import jakarta.persistence.PrePersist;
import jakarta.persistence.Table;
import java.time.Instant;
import java.util.UUID;

/** Generated regression test and sandbox execution telemetry for a semantic finding. */
@Entity
@Table(name = "generated_tests")
public class GeneratedTestEntity {

    @Id
    @GeneratedValue(strategy = GenerationType.UUID)
    private UUID id;

    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "finding_id", nullable = false)
    private FindingEntity finding;

    @Column(name = "external_test_id", nullable = false, length = 200)
    private String externalTestId;

    @Column(nullable = false, length = 50)
    private String language;

    @Column(name = "junit_filename", nullable = false, length = 255)
    private String junitFilename;

    @Column(name = "junit_code", nullable = false, columnDefinition = "TEXT")
    private String junitCode;

    @Column(name = "contract_test_filename", nullable = false, length = 255)
    private String contractTestFilename;

    @Column(name = "contract_test_code", nullable = false, columnDefinition = "TEXT")
    private String contractTestCode;

    @Column(name = "citations_json", nullable = false, columnDefinition = "TEXT")
    private String citationsJson = "[]";

    @Column(nullable = false)
    private boolean executed;

    private Boolean reproduced;

    @Column(name = "resulting_status", length = 30)
    private String resultingStatus;

    @Column(name = "exit_code")
    private Integer exitCode;

    @Column(name = "timed_out", nullable = false)
    private boolean timedOut;

    @Column(name = "sandbox_image", length = 255)
    private String sandboxImage;

    @Column(name = "docker_flags_json", nullable = false, columnDefinition = "TEXT")
    private String dockerFlagsJson = "[]";

    @Column(columnDefinition = "TEXT")
    private String stdout;

    @Column(columnDefinition = "TEXT")
    private String stderr;

    @Column(name = "duration_ms")
    private Integer durationMs;

    @Column(name = "created_at", nullable = false)
    private Instant createdAt;

    @Column(name = "executed_at")
    private Instant executedAt;

    @PrePersist
    void onCreate() {
        if (createdAt == null) {
            createdAt = Instant.now();
        }
        if (citationsJson == null) {
            citationsJson = "[]";
        }
        if (dockerFlagsJson == null) {
            dockerFlagsJson = "[]";
        }
    }

    public UUID getId() {
        return id;
    }

    public void setId(UUID id) {
        this.id = id;
    }

    public FindingEntity getFinding() {
        return finding;
    }

    public void setFinding(FindingEntity finding) {
        this.finding = finding;
    }

    public String getExternalTestId() {
        return externalTestId;
    }

    public void setExternalTestId(String externalTestId) {
        this.externalTestId = externalTestId;
    }

    public String getLanguage() {
        return language;
    }

    public void setLanguage(String language) {
        this.language = language;
    }

    public String getJunitFilename() {
        return junitFilename;
    }

    public void setJunitFilename(String junitFilename) {
        this.junitFilename = junitFilename;
    }

    public String getJunitCode() {
        return junitCode;
    }

    public void setJunitCode(String junitCode) {
        this.junitCode = junitCode;
    }

    public String getContractTestFilename() {
        return contractTestFilename;
    }

    public void setContractTestFilename(String contractTestFilename) {
        this.contractTestFilename = contractTestFilename;
    }

    public String getContractTestCode() {
        return contractTestCode;
    }

    public void setContractTestCode(String contractTestCode) {
        this.contractTestCode = contractTestCode;
    }

    public String getCitationsJson() {
        return citationsJson;
    }

    public void setCitationsJson(String citationsJson) {
        this.citationsJson = citationsJson;
    }

    public boolean isExecuted() {
        return executed;
    }

    public void setExecuted(boolean executed) {
        this.executed = executed;
    }

    public Boolean getReproduced() {
        return reproduced;
    }

    public void setReproduced(Boolean reproduced) {
        this.reproduced = reproduced;
    }

    public String getResultingStatus() {
        return resultingStatus;
    }

    public void setResultingStatus(String resultingStatus) {
        this.resultingStatus = resultingStatus;
    }

    public Integer getExitCode() {
        return exitCode;
    }

    public void setExitCode(Integer exitCode) {
        this.exitCode = exitCode;
    }

    public boolean isTimedOut() {
        return timedOut;
    }

    public void setTimedOut(boolean timedOut) {
        this.timedOut = timedOut;
    }

    public String getSandboxImage() {
        return sandboxImage;
    }

    public void setSandboxImage(String sandboxImage) {
        this.sandboxImage = sandboxImage;
    }

    public String getDockerFlagsJson() {
        return dockerFlagsJson;
    }

    public void setDockerFlagsJson(String dockerFlagsJson) {
        this.dockerFlagsJson = dockerFlagsJson;
    }

    public String getStdout() {
        return stdout;
    }

    public void setStdout(String stdout) {
        this.stdout = stdout;
    }

    public String getStderr() {
        return stderr;
    }

    public void setStderr(String stderr) {
        this.stderr = stderr;
    }

    public Integer getDurationMs() {
        return durationMs;
    }

    public void setDurationMs(Integer durationMs) {
        this.durationMs = durationMs;
    }

    public Instant getCreatedAt() {
        return createdAt;
    }

    public void setCreatedAt(Instant createdAt) {
        this.createdAt = createdAt;
    }

    public Instant getExecutedAt() {
        return executedAt;
    }

    public void setExecutedAt(Instant executedAt) {
        this.executedAt = executedAt;
    }
}
