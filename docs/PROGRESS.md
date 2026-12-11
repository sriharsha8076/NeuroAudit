# NeuroAudit Progress Checklist

Legend: `[ ]` todo, `[~]` in progress, `[x]` done (with date and commit hash).

## PHASE 1: MVP (one microservice app + one hidden semantic bug + one RAG investigation)

- [x] **S01** Scaffold monorepo `neuroaudit/`: `frontend/`, `backend/neuroaudit-api/`
  (package `com.neuroaudit.{auth,project,ingestion,analysis,findings,evidence,reports}`),
  `ai-engine/{ingestion,parsers,embeddings,retrieval,graph,semantic_rules,detection,agents,test_generation,evaluation}`,
  `demo/chargesphere/`, `benchmark/{valid_events,corrupted_events,expected_results}`,
  `infrastructure/{kafka,postgres,qdrant,neo4j}`, `docs/`, `docker-compose.yml`, `README.md`,
  `.gitignore`, `.env.example`, `AGENTS.md`, `GEMINI.md`, `PROGRESS/HANDOFF/DECISIONS`.
  Record D1: "Build GitHub/ZIP repository analyzer first; live Kafka monitoring is a later advanced feature." `git init` + first commit.
  - **CHECK:** tree exists, tracking files written, committed.
  - **STATUS:** Done on `2026-12-11` | Commit: `7c69a27`

- [x] **S02** Demo app (`demo/chargesphere`): `charging-service` and `billing-service` (Spring
  Boot, Java 17), Kafka topic `energy.consumed`, JSON event schema
  `(stationId, sessionId, energy, unit, timestamp)`, billing computes `cost = kWh x tariff`.
  `docker-compose` runs Kafka + both services. CORRECT version.
  - **CHECK:** send an event with 25 kWh, billing logs the correct amount; unit tests pass.
  - **STATUS:** Done on `2026-12-11` | Implementation commit: `be4ae99`, verified/completed commit: `ab67bfb`

- [x] **S03** Inject bug on branch/flag `bug/unit-mismatch`: `charging-service` emits Wh
  (e.g. `25000`, unit `"Wh"`); `billing-service` still treats the number as kWh.
  - **CHECK:** end to end shows a wrong bill with no exception; keep a test proving it.
  - **STATUS:** Done on `2026-12-11` | Bug branch commit: `abd2a9c` (`origin/bug/unit-mismatch`); tracking commit on `main`: see `git log -1` for `[S03]`.

- [x] **S04** `ai-engine` skeleton (FastAPI, `/health`, config via env) + repository ingestion
  (ZIP and GitHub URL clone to a temp workspace, file filtering, secret and
  build-folder exclusion) + parsers (Java via tree-sitter or javaparser-like
  approach, JSON, YAML, `pom.xml`, OpenAPI, SQL, Markdown).
  - **CHECK:** pytest passes; ingesting `demo/chargesphere` returns file inventory with zero secrets leaked.
  - **STATUS:** Done on `2026-12-11` | Commit: see `git log -1` for `[S04]`.

- [x] **S05** Project intelligence: detect services (from pom/modules), REST endpoints,
  Kafka producers/consumers (`KafkaTemplate`, `@KafkaListener`), event classes,
  fields, units (from schema, constants, field names, comments), DB tables ->
  internal project model as JSON, each fact with file + line range.
  - **CHECK:** model for the demo lists both services, the topic, the producer -> consumer link, and the energy field with its unit on each side.
  - **STATUS:** Done on `2026-12-11` | Commit: see `git log -1` for `[S05]`.

- [x] **S06** Deterministic unit-mismatch detector: compare producer-declared/emitted unit
  vs consumer-assumed unit across the event link. Output CANDIDATE finding
  `{category, severity, services, event, field, evidence[]}`.
  - **CHECK:** fires on bug branch, silent on correct version (both unit tests).
  - **STATUS:** Done on `2026-12-11` | Commit: see `git log -1` for `[S06]`.

- [x] **S07** RAG indexing: chunking (code by method/class, config by key block),
  BGE-M3 embeddings, Qdrant with per-project namespace, BM25 index, hybrid
  retrieval (RRF fusion), metadata filters (service, file, event, field).
  - **CHECK:** query `"energy consumer implementation"` returns `billing-service` listener code in the top 3; project isolation test passes.
  - **STATUS:** Done on `2026-12-11` | Commit: see `git log -1` for `[S07]`.

- [x] **S08** LLM investigation (Gemini): query rewriting from finding -> retrieval ->
  structured JSON diagnosis (`what`, `origin`, `impact`, `why`, `fix`, `confidence`)
  with claim-level citations (file + lines) validated against retrieved
  evidence; prompt-injection guard; reject uncited claims.
  - **CHECK:** schema-valid diagnosis for the demo bug; injected malicious comment in a test repo does not change output; unit tests with mocked LLM pass.
  - **STATUS:** Done on `2026-12-11` | Commit: see `git log -1` for `[S08]`.

- [x] **S09** Test generation + sandbox: generate a regression test (JUnit for the Java
  consumer, or pytest contract test) reproducing the Wh/kWh issue; run inside
  a disposable resource-limited Docker container (no network). Result sets
  finding to VERIFIED (test reproduces) or SUSPECTED (does not).
  - **CHECK:** bug branch -> VERIFIED; correct version -> no finding; sandbox flags verified.
  - **STATUS:** Done on `2026-12-11` | Commit: `be7350f`

- [x] **S10** Spring Boot backend: Flyway schema (all tables), register/login with JWT,
  project CRUD, ZIP upload, async analysis jobs (status polling) calling the
  AI engine, findings/evidence/tests endpoints, per-user authorization.
  - **CHECK:** integration tests (Testcontainers) cover full API flow; another user cannot access my project.
  - **STATUS:** Done on `2026-12-11` | Commit: `afd9420`

- [x] **S11** React dashboard: login, project upload, analysis status, findings list with
  severity and status badges, evidence viewer (file + highlighted lines),
  diagnosis panel, generated test + execution result.
  - **CHECK:** manual walkthrough on demo project works; frontend build passes.
  - **STATUS:** Done on `2026-12-11` | Commit: `100a266`

- [x] **S12** MVP end-to-end demo script + README with screenshots + `docker-compose up`
  for the whole platform. Tag `v0.1.0`.
  - **CHECK:** fresh clone -> compose up -> upload demo bug ZIP -> VERIFIED finding on dashboard.
  - **STATUS:** Done on `2026-12-11` | Commit: see `git log -1` for `[S12]` (tagged `v0.1.0`).

## PHASE 2: DEPTH

- [x] **S13** Detectors, one sub-step each with a positive and negative test and CANDIDATE evidence:
  - [x] **S13a** currency (rupees vs paise)
  - [x] **S13b** timestamp/timezone
  - [x] **S13c** state-transition (state machines)
  - [x] **S13d** event-ordering
  - [x] **S13e** duplicate/idempotency
  - [x] **S13f** relationship (payment references wrong session)
  - [x] **S13g** business-invariant (`refund <= captured`)
  Extend demo with a settlement service and payment events to host these bugs on flagged branches.
  - **CHECK:** positive and negative tests pass with CANDIDATE evidence across S13a..S13g on the extended demo.
  - **STATUS:** Done on `2026-12-11` | Commit: see `git log -1` for `[S13]` (with 7 flagged `bug/*` branches off `5ed7149`).

- [x] **S14** Neo4j knowledge graph (schema in `AGENTS.md`) built from the project model;
  graph-assisted retrieval; impact analysis (`"which services/APIs/data are affected"`).
  - **CHECK:** Neo4j graph populated from demo model; impact analysis query returns affected services/events/fields.
  - **STATUS:** Done on `2026-12-11` | Commit: see `git log -1` for `[S14]`.

- [x] **S15** Five RAG pipelines (Code, Contract, Business, Historical, Lineage) with a router.
  - **CHECK:** router routes queries to the intended pipelines and retrieval tests pass.
  - **STATUS:** Done on `2026-12-11` | Commit: see `git log -1` for `[S15]`.

- [x] **S16** Cross-encoder reranker, query rewriting, contextual compression.
  - **CHECK:** retrieval pipeline tests verify reranking, query rewriting, and compression behavior.
  - **STATUS:** Done on `2026-12-11` | Commit: see `git log -1` for `[S16]`.

- [x] **S17** LangGraph investigation agent: detect -> rewrite -> retrieve -> expand graph
  -> rerank -> diagnose -> generate test -> verify, with state, retries, and trace.
  - **CHECK:** agent executes end-to-end investigation workflow with recorded trace and retry handling.
  - **STATUS:** Done on `2026-12-11` | Commit: see `git log -1` for `[S17]`.

- [x] **S18** Dashboard v2: service dependency graph, RAG retrieval trace, severity/risk
  overview, project health report endpoint + page.
  - **CHECK:** frontend build passes and health report endpoint + UI panels render project data.
  - **STATUS:** Done on `2026-12-11` | Commit: see `git log -1` for `[S18]` (Phase 2 complete).

## PHASE 3: RESEARCH EVALUATION

- [x] **S19** Benchmark: publish valid and semantically corrupted event streams across all
  categories plus ground-truth labels; `benchmark_runner.py`.
  - **CHECK:** benchmark dataset and ground-truth labels load cleanly and `benchmark_runner.py` executes.
  - **STATUS:** Done on `2026-12-11` | Commit: see `git log -1` for `[S19]`.

- [x] **S20** Run four configs: A JSON Schema only; B deterministic rules; C hybrid
  RAG + LLM; D graph-RAG + rules + test verification.
  - **CHECK:** all four configurations execute reproducibly via benchmark runner and produce recorded outputs.
  - **STATUS:** Done on `2026-12-11` | Commit: see `git log -1` for `[S20]`.

- [x] **S21** Metrics: precision, recall, false-positive rate, detection latency, evidence
  correctness, test reproduction rate; RAGAS for retrieval/faithfulness;
  write `docs/evaluation-report.md` with tables and honest limitations.
  - **CHECK:** metrics computed and `docs/evaluation-report.md` committed with tables and honest limitations.
  - **STATUS:** Done on `2026-12-11` | Commit: see `git log -1` for `[S21]` (Phase 3 complete).

## PHASE 4: RELEASE

- [ ] **S22** Optional live Kafka monitoring mode (consume events, apply semantic rules in real time).
  - **CHECK:** live Kafka consumer mode flags corrupted stream events in real time without interfering with repository analysis.

- [ ] **S23** Dockerize all services, production compose, AWS EC2 deployment guide + deploy.
  - **CHECK:** all service Dockerfiles build, production compose validates/runs, deployment guide verified.

- [ ] **S24** Final docs: `architecture.md`, `api-documentation.md`, `rag-pipeline.md`,
  `novelty-review.md` (honest), demo script, polished `README.md`. Tag `v1.0.0`.
  - **CHECK:** all final docs complete, full test suite passes, tagged `v1.0.0`.
