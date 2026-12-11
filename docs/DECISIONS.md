# NeuroAudit Architecture & Engineering Decisions

## D1 — Build GitHub/ZIP repository analyzer first; live Kafka monitoring is a later advanced feature
- **Date:** 2026-12-11
- **Step:** S01
- **Decision:** Build GitHub/ZIP repository analyzer first; live Kafka monitoring is a later advanced feature.
- **Reason:** Static and cross-service semantic analysis of source repositories (plus contract, config, and docs indexing) produces deterministic, evidence-grounded findings (`file` + `line_start`..`line_end`) and reproducible sandboxed regression tests without requiring runtime instrumentation or live broker access in target clusters. Live Kafka stream monitoring will be added later in Phase 4 (`S22`) on top of the same semantic rules.

## D2 — Use `d:\NeuroAudit` directly as the monorepo root
- **Date:** 2026-12-11
- **Step:** S01
- **Decision:** Place the monorepo directories (`frontend/`, `backend/`, `ai-engine/`, `demo/`, `benchmark/`, `infrastructure/`, `docs/`) directly at the repository root (`NeuroAudit.git`) rather than nesting a duplicate `neuroaudit/` folder inside the repo.
- **Reason:** The workspace and remote repository (`NeuroAudit.git`) are already named `NeuroAudit`. Keeping the scaffold at the root ensures a fresh `git clone` immediately exposes `docker-compose.yml`, `AGENTS.md`, `docs/PROGRESS.md`, and all modules cleanly.

## D3 — Use `main` as the primary Git branch
- **Date:** 2026-12-11
- **Step:** S01
- **Decision:** Initialize the repository with branch `main` (`git init -b main`) instead of the host's default `master`.
- **Reason:** Matches standard GitHub repository conventions and keeps remote branch references (`origin/main`) consistent across sessions and contributors.

## D4 — Use `.gitkeep` and package `__init__.py` files for empty scaffold directories
- **Date:** 2026-12-11
- **Step:** S01
- **Decision:** Add `.gitkeep` in empty scaffold directories and `__init__.py` in `ai-engine` Python module directories.
- **Reason:** Git does not track empty directories; keeping minimal marker files guarantees the full scaffolded directory tree is preserved on every fresh clone while keeping all packages clean for subsequent steps.

## D5 — ChargeSphere Spring Boot 3.3.4, Maven Wrapper, and decoupled Kafka JSON DTOs
- **Date:** 2026-12-11
- **Step:** S02
- **Decision:** Build `demo/chargesphere` on Spring Boot `3.3.4` (Java 17) with an embedded Maven Wrapper (`mvnw` / `mvnw.cmd`), and give `charging-service` and `billing-service` independent `EnergyConsumedEvent` classes with `spring.json.add.type.headers=false` / `spring.json.use.type.headers=false`.
- **Reason:** `mvn` is not required on the host PATH when a Maven Wrapper is checked in, and independent producer/consumer DTOs without Java class-name headers accurately reflect microservice service boundaries where silent semantic mismatches (e.g., `Wh` vs `kWh` in `S03`) occur without serialization exceptions.

## D6 — Isolate the Wh/kWh semantic bug on Git branch `bug/unit-mismatch` while keeping `main` clean
- **Date:** 2026-12-11
- **Step:** S03
- **Decision:** Implement the `Wh` emission bug and `UnitMismatchBugProofTest` on dedicated branch `bug/unit-mismatch` (`abd2a9c`), keeping `main` as the clean `kWh` baseline version.
- **Reason:** Keeping `main` purely `kWh` prevents synthetic runtime toggle branches in `ChargingEventProducer` from creating ambiguity during static AST/RAG extraction (`S05`) and ensures deterministic detectors/sandbox verification (`S06`, `S09`, `S12`) have unambiguous positive (`bug/unit-mismatch`) and negative (`main`) targets.

## D7 — Tree-sitter Java AST, defusedxml POM parsing, and syntax-safe secret redaction tokens
- **Date:** 2026-12-11
- **Step:** S04
- **Decision:** Parse Java sources with `tree-sitter` + `tree-sitter-java`, `pom.xml` with `defusedxml` (blocking XXE), YAML with `yaml.compose_all` for exact node line spans, and use alphanumeric `REDACTED_SECRET` / `REDACTED_TOKEN` replacement tokens during secret redaction.
- **Reason:** `tree-sitter-java` yields exact 1-indexed line ranges for annotations, fields, comments, and method invocations needed by `S05` evidence grounding; `defusedxml` protects against XXE in untrusted repos; and bracketed or asterisked tokens like `[REDACTED]` or `***REDACTED***` break unquoted YAML parsing (flow sequences / aliases), whereas plain alphanumeric tokens preserve valid downstream YAML/config parsing.

## D8 — Exclude `src/test/` from ProjectModel extraction and trace listener collaborators
- **Date:** 2026-12-11
- **Step:** S05
- **Decision:** Exclude `src/test/` Java files when extracting production `ProjectModel` components (`services`, `endpoints`, `kafka_producers`, `kafka_consumers`), resolve `@Value` annotations on constructor parameters, and trace `@KafkaListener` calls into injected collaborating service classes (e.g. `BillingService`).
- **Reason:** Test suites (such as `EnergyConsumedListenerTest`) instantiate test `KafkaTemplate` producers inside consumer services, which would create spurious producer->consumer self-links if included; meanwhile real Spring Boot services routinely inject `@Value` topics via constructors and delegate business logic (and unit assumptions) from `@KafkaListener` to `@Service` collaborators.

## D9 — Require two-sided unit signals before firing deterministic UNIT_MISMATCH
- **Date:** 2026-12-11
- **Step:** S06
- **Decision:** Only emit `UNIT_MISMATCH` (`CANDIDATE`) when both `producer_unit` and `consumer_unit` are explicitly observed on an `EventLinkInfo` shared field and differ (ignoring equivalent aliases like `INR`/`rupees`), assigning `CRITICAL` severity when the scale factor magnitude is `>= 100x` or domains are incompatible.
- **Reason:** Requiring signals on both sides keeps false positives near zero on partially documented services, while magnitude-aware severity surfaces silent 100x–1000x billing/energy errors (e.g., `Wh` vs `kWh`) at `CRITICAL` priority.

## D10 — Dual-mode BGE-M3 + deterministic 1024-dim embedder and per-project Qdrant isolation
- **Date:** 2026-12-11
- **Step:** S07
- **Decision:** Implement `BgeM3Embedder` (`BAAI/bge-m3`, 1024-dim) with lazy `FlagEmbedding`/`sentence-transformers` loading alongside a deterministic 1024-dim `LocalSemanticEmbedder` (controlled via `EMBEDDING_BACKEND`), and isolate Qdrant using per-project collections (`neuroaudit_<project>_<hash>`) combined with mandatory `project_id` payload filters.
- **Reason:** Keeps CI and unit tests fast and offline-safe without pulling multi-GB weights on every run while keeping the real `qdrant-client` + `rank_bm25` + RRF pipeline and `BAAI/bge-m3` production interface intact, and provides defense-in-depth multi-tenant isolation across Qdrant collections and payload filters.

## D11 — Structured Gemini JSON output with dual-layer prompt-injection guard and strict citation validation
- **Date:** 2026-12-11
- **Step:** S08
- **Decision:** Use the official `google-genai` SDK with Pydantic `DiagnosisOutput` schema enforcement, delimit all repository context inside `<<<UNTRUSTED_EVIDENCE_DATA>>>` after escaping/neutralizing injection directives (`prompt_guard.py`), and enforce strict span containment (`ev_start <= citation.line_start <= citation.line_end <= ev_end`) against retrieved chunks and finding evidence (`citation_validator.py`).
- **Reason:** Combining input sanitization + explicit delimiter isolation with deterministic post-LLM schema and line-span verification prevents untrusted repository comments from hijacking diagnoses and ensures uncited or hallucinated file/line claims are rejected before surfacing results.

## D12 — Dual test generation (JUnit 5 + sandboxed pytest contract) in a hardened `--network=none` Alpine container
- **Date:** 2026-12-11
- **Step:** S09
- **Decision:** Generate both a developer-facing JUnit 5 regression test (`UnitMismatchRegressionTest.java`) and an executable `pytest` contract verification test (`test_unit_mismatch_contract.py`) that runs inside a dedicated `neuroaudit-sandbox:latest` container (`--rm --network=none --read-only --tmpfs /tmp:rw,noexec,nosuid,size=64m --cpus 1.0 --memory 512m --pids-limit 128 --cap-drop=ALL --security-opt=no-new-privileges:true`) with the sanitized repository copy mounted `:ro`.
- **Reason:** Running `mvn test` inside a `--network=none` sandbox fails on arbitrary uploaded Java repositories lacking pre-cached Maven dependencies, whereas a self-contained Alpine `pytest` contract test evaluates the actual read-only mounted repository code deterministically in ~2 seconds with strict network/filesystem/process isolation.

## D13 — Non-blocking async job dispatch, resilient LLM fallback, and Testcontainers 1.21.4
- **Date:** 2026-12-11
- **Step:** S10
- **Decision:** Persist `PENDING` analysis jobs in a committed transaction before dispatching `@Async("analysisTaskExecutor")` execution, treat optional RAG/Gemini `/investigate` failures (e.g. `503` missing API key) as non-fatal job warnings while preserving deterministic `CANDIDATE` findings, and override `<testcontainers.version>` to `1.21.4` in `backend/neuroaudit-api/pom.xml`.
- **Reason:** Committing the `PENDING` row before asynchronous dispatch avoids worker race conditions while keeping `POST /api/projects/{id}/analyze` non-blocking (`202 Accepted`); degrading gracefully on optional LLM/RAG enrichment keeps deterministic detection and sandbox verification usable even without live Gemini credentials; and Testcontainers `1.21.4` upgrades `docker-java` so integration tests run cleanly against Docker Engine 29+ (minimum API `1.40`).

## D14 — Secret-redacting ZIP source preview endpoint and Vitest/Vite API proxy for the React dashboard
- **Date:** 2026-12-11
- **Step:** S11
- **Decision:** Serve numbered source lines for uploaded ZIP archives through `GET /api/projects/{id}/file-content?path=...` backed by `SecretSanitizer` (blocking `.git`/`.env`/key files and traversal paths and redacting inline secrets before display), and configure Vite (`frontend/vite.config.ts`) to proxy `/api` to `http://localhost:8080` with `VITE_API_BASE_URL` override support.
- **Reason:** Displaying file-and-line-highlighted evidence in the browser requires reading the exact source lines without exposing raw secrets or archive paths, while supporting both `VITE_API_BASE_URL` and relative `/api` keeps local Vite dev and upcoming containerized reverse-proxy deployments (`S12`) working seamlessly.

## D15 — Containerized DooD sandbox mount auto-resolution, sandbox-builder init service, and bash Qdrant healthcheck
- **Date:** 2026-12-11
- **Step:** S12
- **Decision:** Auto-resolve the host bind-mount source path in `ai-engine/test_generation/sandbox.py` (`resolve_host_mount_path`) via `SANDBOX_HOST_WORKSPACE_ROOT` or `docker inspect` when running inside a container (`/.dockerenv`), run a `sandbox-builder` one-shot service in `docker-compose.yml` to build `neuroaudit-sandbox:latest`, mount Kafka data at `/var/lib/kafka/data` (owned by `appuser`), and use a `bash /dev/tcp` healthcheck for `qdrant/qdrant:v1.12.1`.
- **Reason:** When `ai-engine` runs in Docker Compose and launches sibling `--network=none --read-only` sandbox containers via `/var/run/docker.sock`, the Docker daemon resolves `-v` paths on the host rather than inside the `ai-engine` container; `sandbox-builder` guarantees `neuroaudit-sandbox:latest` exists on a fresh clone with zero manual pre-build steps; `/var/lib/kafka/data` avoids root-owned `/tmp/kraft-combined-logs` permission errors; and `qdrant/qdrant:v1.12.1` ships `bash` without `wget`/`curl`.

## D16 — Extended ChargeSphere `settlement-service` and composable S13a..S13g deterministic semantic detectors
- **Date:** 2026-12-11
- **Step:** S13
- **Decision:** Keep ChargeSphere `main` 100% semantically consistent across `charging-service`, `billing-service`, and the new `settlement-service` (`payment.captured`, `payment.refund.requested`, `settlement.completed`), host each `S13a..S13g` bug on a dedicated flagged branch (`bug/currency-mismatch`, `bug/timezone-mismatch`, `bug/state-transition`, `bug/event-ordering`, `bug/duplicate-idempotency`, `bug/relationship-mismatch`, `bug/business-invariant`) off baseline `5ed7149`, route currency mismatches (`paise` vs `rupees`) through `CURRENCY_MISMATCH` in `detection/unit_mismatch.py`, extract shared ID/evidence helpers into `detection/common.py`, and exclude timezone units from `evaluate_unit_pair` so `TIMEZONE_MISMATCH` remains strictly owned by `S13b`.
- **Reason:** Keeping `main` clean proves zero false positives across all eight deterministic detectors while enabling reproducible single-bug testing via `git archive <branch>:demo/chargesphere` across every category without cross-category noise or duplicated detector scaffolding.

## D17 — Dual Neo4j Bolt / in-memory knowledge graph backend and multi-hop graph-assisted RRF expansion
- **Date:** 2026-12-11
- **Step:** S14
- **Decision:** Implement `ai-engine/graph/` (`builder.py`, `neo4j_store.py`, `models.py`) modeling all seven `AGENTS.md` node/edge schema pairs (`Service-PRODUCES->Event`, `Service-CONSUMES->Event`, `Event-CONTAINS->Field`, `Field-HAS_UNIT->Unit`, `Service-USES->DatabaseTable`, `API-CALLS->Service`, `Rule-CONSTRAINS->Field`) strictly stamped and filtered by `project_id`, supporting both real Neo4j 5.25 Cypher persistence via the official `neo4j` Bolt driver (`NEO4J_BACKEND=neo4j` or `auto` when reachable) and an isolated in-memory graph backend for zero-dependency unit tests, plus `HybridRetriever.search_with_graph(...)` / `/graph/*` endpoints.
- **Reason:** Canonical topic-keyed `Event` nodes connect upstream producers and downstream consumers across multi-hop event chains (`charging-service -> energy.consumed -> billing-service -> payment.captured -> settlement-service -> settlements`), enabling impact analysis and cross-service RAG query expansion with strict `project_id` isolation in both local unit suites and live Neo4j Compose deployments.

## D18 — Deterministic 5-pipeline query router and non-destructive incident indexing
- **Date:** 2026-12-11
- **Step:** S15
- **Decision:** Implement five parameterized RAG pipeline wrappers (`CodeRagPipeline`, `ContractRagPipeline`, `BusinessRagPipeline`, `HistoricalRagPipeline`, `LineageRagPipeline`) sharing `ScopedRagPipeline`, synthesize evidence-linked `lineage` chunks during `chunk_inventory(..., project_model=...)`, ingest postmortem docs and structured `HistoricalIncident` records via non-destructive `HybridRetriever.index_incidents(...)` (`replace=False` in Qdrant + `BM25Index.add_chunks`), and dispatch queries through `RagPipelineRouter` with weighted cross-pipeline RRF in `FivePipelineRagEngine`.
- **Reason:** Using a single shared vector/BM25 collection per project partitioned by `pipeline` metadata eliminates redundant embedding passes while keeping strict `project_id` isolation, supporting incremental addition of verified incidents without rebuilding code chunks, and allowing interpretable single- or multi-pipeline query routing.

## D19 — Dual `bge-reranker` adapter, multi-angle query rewriting, and line-preserving contextual compression
- **Date:** 2026-12-11
- **Step:** S16
- **Decision:** Mirror `BgeM3Embedder` (`D10`) for cross-encoder reranking (`BgeCrossEncoderReranker` for `FlagEmbedding.FlagReranker` / `sentence_transformers.CrossEncoder` using `BAAI/bge-reranker-base`, plus `LocalCrossEncoderReranker` modeling query-line proximity and bigram phrase interactions offline), unify finding and natural-language query rewriting in `RagQueryRewriter`, and implement `ContextualCompressor` emitting line-numbered excerpts (`L<num>: ...`) strictly bounded inside `[original_line_start, original_line_end]`, wired via `AdvancedRagPipeline` (`/rag/rewrite`, `/rag/advanced-query`).
- **Reason:** Keeps CI fast and offline-safe while retaining the real `BAAI/bge-reranker-base` interface, avoids duplicate rewriting logic between agents and retrieval, and preserves exact original file line numbers across compressed contexts so downstream citation validators (`S08`, `S17`) never lose line-level grounding.

## D20 — Stateful LangGraph 8-node workflow with conditional citation/timeout retries and immutable execution trace
- **Date:** 2026-12-11
- **Step:** S17
- **Decision:** Implement `LangGraphInvestigationWorkflow` (`langgraph>=0.2.0` `StateGraph` over typed `InvestigationGraphState`) in `ai-engine/agents/langgraph_agent.py` executing `detect -> rewrite -> retrieve -> expand_graph -> rerank -> diagnose -> generate_test -> verify`, with conditional edges looping `diagnose -> retrieve` (broadened unfiltered search + `PREVIOUS_VALIDATION_ERROR` feedback) on first `EvidenceBoundError`, `diagnose -> diagnose` on subsequent retryable errors, and `verify -> verify` on sandbox timeouts, recording an ordered list of `TraceStep` events and exposing `/workflow/investigate-finding` and `/workflow/investigate-zip`.
- **Reason:** Using an explicit LangGraph state machine makes retries inspectable, bounds recovery attempts deterministically (`max_retries`), captures per-node latency and metadata for Dashboard v2 trace views (`S18`), and cleanly separates offline/sandbox test verification from LLM diagnosis retries.

## D21 — Enriched Project Health Report & RAG trace endpoints and tabbed Dashboard v2 workspace
- **Date:** 2026-12-11
- **Step:** S18
- **Decision:** Compute live `healthScore` (`0..100`), `riskLevel`, `verificationRate`, per-service `ServiceHealthSummary`, `RagRetrievalTraceItem` extracts (`rewrittenQueries`, `retrievedChunkIds`, `validatedCitationsCount`, `rejectedClaims`, `injectionAttemptsDetected`), and prioritized recommendations directly inside `GET /api/projects/{id}/report` and `GET /api/projects/{id}/rag-trace` without Flyway schema churn, and organize Dashboard v2 (`frontend/src/`) into three workspace views (`Findings & Evidence`, `Architecture & RAG Trace`, `Health Report`) hosting `ServiceDependencyGraph`, `RiskOverviewPanel`, `RagRetrievalTracePanel`, and `ProjectHealthReportPage`.
- **Reason:** Deriving live health/trace metrics over persisted `services`, `dependencies`, `findings`, and `diagnosisJson` guarantees `VERIFIED`/`SUSPECTED` updates reflect immediately in reports while preserving 100% backward compatibility with existing Phase 1 integration contracts and JWT ownership guards.

## D22 — Schema-valid published semantic benchmark dataset and extensible multi-config runner
- **Date:** 2026-12-11
- **Step:** S19
- **Decision:** Publish 20 reproducible event stream cases (`10` semantically corrupted streams covering all `8` categories in `benchmark/corrupted_events/` and `10` aligned reference streams in `benchmark/valid_events/`), paired with Draft 2020-12 JSON Schemas (`benchmark/event_schemas.json`) and annotated `benchmark/expected_results/ground_truth.json` (`relevant_rag_files`, `expected_evidence_files`, `repo_ref`), evaluated via `ai-engine/evaluation/` and invoked through top-level `benchmark/benchmark_runner.py` with a config-registry architecture (`CONFIG_REGISTRY`).
- **Reason:** Ensuring every corrupted stream strictly passes JSON Schema validation proves why schema-only checks (`Config A`) score `0.00` recall on cross-service semantic bugs, while pairing each case with an actual `git archive` ChargeSphere branch (`main` / `bug/*`) keeps `Config B` (`S19`) and upcoming `Config C`/`Config D` (`S20`) + RAGAS evaluation (`S21`) 100% grounded, deterministic, and non-duplicative.

## D23 — Reproducible four-config ablation adapters and full 8-category sandbox verification
- **Date:** 2026-12-11
- **Step:** S20
- **Decision:** Implement `hybrid_rag_llm` (`Config C`, multi-aspect `HybridRetriever` with `project_model=None` and zero AST/graph/sandbox assistance, via `OfflineRagChunkClassifier` or live `GeminiRagStreamClassifier`) and `graph_rag_rules_verify` (`Config D`, full `LangGraphInvestigationWorkflow` via `EvidenceGroundingLLM` or `GeminiLLMClient` plus graph-connected per-service pulls inside `_node_expand_graph`), and extend `ai-engine/test_generation/generator.py` to produce category-specific read-only sandbox verification tests for all `8` categories (`S06` + `S13a..S13g`), recording live Docker outputs to `benchmark/results/s20_four_config_results.json`.
- **Reason:** Keeping Config C free of deterministic AST rules, graph expansion, and sandbox execution makes the ablation empirically honest (`Config C` hits single-side producer mismatches cleanly at `0.40` recall / `0.50` retrieval recall while missing cross-boundary consumer constants/guards), whereas extending live `neuroaudit-sandbox:latest` verification across all `8` categories enables `Config D` to verify every corrupted branch (`1.00` recall, `1.00` reproduction rate, `0.00` FPR) reproducibly offline or with live Gemini/Docker.

## D24 — RAGAS SingleTurnSample dataset export paired with deterministic reference retrieval & citation faithfulness scoring
- **Date:** 2026-12-11
- **Step:** S21
- **Decision:** Add `ragas>=0.4.0` to `ai-engine/requirements.txt` and build `ai-engine/evaluation/ragas_eval.py` + `metrics.py` exporting every benchmark outcome into native `ragas.SingleTurnSample` / `EvaluationDataset` records (`retrieved_context_ids` vs `reference_context_ids`, ordered `retrieved_contexts`), computing AP@K `Context Precision`, file-level `Context Recall`, citation-validated `Faithfulness` (reporting both full corrupted coverage and conditional faithfulness on emitted diagnoses), and `Answer Relevancy` alongside min/median/mean/p95/max latency and per-category matrices rendered dynamically into `docs/evaluation-report.md`.
- **Reason:** Anchoring retrieval precision/recall and faithfulness directly on verified `SingleTurnSample` spans and `validate_diagnosis_citations()` output ensures 100% deterministic reproducibility without paid judge-LLM variance while explicitly documenting neural-embedding and live-LLM judge limitations in `docs/evaluation-report.md`.
