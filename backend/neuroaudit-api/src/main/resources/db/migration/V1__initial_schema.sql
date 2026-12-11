-- NeuroAudit initial PostgreSQL schema (S10)

CREATE TABLE users (
    id            UUID PRIMARY KEY,
    username      VARCHAR(100) NOT NULL UNIQUE,
    email         VARCHAR(255) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    role          VARCHAR(50)  NOT NULL DEFAULT 'USER',
    created_at    TIMESTAMPTZ  NOT NULL
);

CREATE TABLE projects (
    id               UUID PRIMARY KEY,
    owner_id         UUID         NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    name             VARCHAR(200) NOT NULL,
    description      TEXT,
    source_type      VARCHAR(30)  NOT NULL,
    repo_url         VARCHAR(1000),
    branch           VARCHAR(200),
    archive_filename VARCHAR(255),
    archive_path     VARCHAR(1000),
    status           VARCHAR(30)  NOT NULL DEFAULT 'CREATED',
    created_at       TIMESTAMPTZ  NOT NULL,
    updated_at       TIMESTAMPTZ  NOT NULL
);

CREATE INDEX idx_projects_owner ON projects (owner_id, created_at DESC);

CREATE TABLE services (
    id            UUID PRIMARY KEY,
    project_id    UUID         NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
    name          VARCHAR(200) NOT NULL,
    root_path     VARCHAR(500) NOT NULL,
    artifact_id   VARCHAR(200),
    port          INTEGER,
    metadata_json TEXT         NOT NULL DEFAULT '{}'
);

CREATE INDEX idx_services_project ON services (project_id);

CREATE TABLE dependencies (
    id                  UUID PRIMARY KEY,
    project_id          UUID         NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
    source_service      VARCHAR(200) NOT NULL,
    target_service      VARCHAR(200) NOT NULL,
    dependency_type     VARCHAR(50)  NOT NULL,
    channel_name        VARCHAR(255),
    event_name          VARCHAR(255),
    evidence_file       VARCHAR(500),
    evidence_line_start INTEGER,
    evidence_line_end   INTEGER
);

CREATE INDEX idx_dependencies_project ON dependencies (project_id);

CREATE TABLE analysis_jobs (
    id             UUID PRIMARY KEY,
    project_id     UUID         NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
    status         VARCHAR(30)  NOT NULL,
    current_stage  VARCHAR(100) NOT NULL DEFAULT 'QUEUED',
    total_services INTEGER      NOT NULL DEFAULT 0,
    total_findings INTEGER      NOT NULL DEFAULT 0,
    error_message  TEXT,
    warnings_json  TEXT         NOT NULL DEFAULT '[]',
    started_at     TIMESTAMPTZ,
    completed_at   TIMESTAMPTZ,
    created_at     TIMESTAMPTZ  NOT NULL
);

CREATE INDEX idx_analysis_jobs_project ON analysis_jobs (project_id, created_at DESC);

CREATE TABLE findings (
    id                  UUID PRIMARY KEY,
    project_id          UUID         NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
    analysis_job_id     UUID REFERENCES analysis_jobs (id) ON DELETE SET NULL,
    external_finding_id VARCHAR(200) NOT NULL,
    status              VARCHAR(30)  NOT NULL,
    category            VARCHAR(100) NOT NULL,
    severity            VARCHAR(30)  NOT NULL,
    services_json       TEXT         NOT NULL DEFAULT '[]',
    event_name          VARCHAR(255) NOT NULL,
    topic               VARCHAR(255) NOT NULL,
    field_name          VARCHAR(255) NOT NULL,
    producer_unit       VARCHAR(100),
    consumer_unit       VARCHAR(100),
    scale_factor        DOUBLE PRECISION,
    title               VARCHAR(500) NOT NULL,
    summary             TEXT         NOT NULL,
    diagnosis_json      TEXT,
    created_at          TIMESTAMPTZ  NOT NULL,
    updated_at          TIMESTAMPTZ  NOT NULL
);

CREATE INDEX idx_findings_project ON findings (project_id, created_at DESC);

CREATE TABLE evidence (
    id           UUID PRIMARY KEY,
    finding_id   UUID          NOT NULL REFERENCES findings (id) ON DELETE CASCADE,
    file_path    VARCHAR(1000) NOT NULL,
    line_start   INTEGER       NOT NULL,
    line_end     INTEGER       NOT NULL,
    service_name VARCHAR(200)  NOT NULL,
    role         VARCHAR(50)   NOT NULL,
    source_kind  VARCHAR(100)  NOT NULL,
    detail       TEXT          NOT NULL
);

CREATE INDEX idx_evidence_finding ON evidence (finding_id);

CREATE TABLE generated_tests (
    id                     UUID PRIMARY KEY,
    finding_id             UUID         NOT NULL REFERENCES findings (id) ON DELETE CASCADE,
    external_test_id       VARCHAR(200) NOT NULL,
    language               VARCHAR(50)  NOT NULL,
    junit_filename         VARCHAR(255) NOT NULL,
    junit_code             TEXT         NOT NULL,
    contract_test_filename VARCHAR(255) NOT NULL,
    contract_test_code     TEXT         NOT NULL,
    citations_json         TEXT         NOT NULL DEFAULT '[]',
    executed               BOOLEAN      NOT NULL DEFAULT FALSE,
    reproduced             BOOLEAN,
    resulting_status       VARCHAR(30),
    exit_code              INTEGER,
    timed_out              BOOLEAN      NOT NULL DEFAULT FALSE,
    sandbox_image          VARCHAR(255),
    docker_flags_json      TEXT         NOT NULL DEFAULT '[]',
    stdout                 TEXT,
    stderr                 TEXT,
    duration_ms            INTEGER,
    created_at             TIMESTAMPTZ  NOT NULL,
    executed_at            TIMESTAMPTZ
);

CREATE INDEX idx_generated_tests_finding ON generated_tests (finding_id, created_at DESC);

CREATE TABLE analysis_reports (
    id              UUID PRIMARY KEY,
    project_id      UUID        NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
    analysis_job_id UUID REFERENCES analysis_jobs (id) ON DELETE SET NULL,
    summary_json    TEXT        NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL
);

CREATE INDEX idx_analysis_reports_project ON analysis_reports (project_id, created_at DESC);
