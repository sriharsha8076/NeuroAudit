# NeuroAudit Handoff State

## Current State
- **Completed Steps:**
  - `S01` (`7c69a27`) — Monorepo scaffold, tracking documents, root configuration.
  - `S02` (`be4ae99`, `ab67bfb`) — `demo/chargesphere/` (`charging-service`, `billing-service`, Kafka `energy.consumed` flow, `cost = kWh x tariff`, unit & `@EmbeddedKafka` tests, Docker Compose E2E verified for `25 kWh` -> `7.50 USD`).
  - `S03` (`abd2a9c` on `bug/unit-mismatch`, `fda819b` on `main`) — Injected `Wh`/`kWh` semantic mismatch on `bug/unit-mismatch` (`25000` `"Wh"` -> `7500.00 USD` with no exception, proved via `UnitMismatchBugProofTest` and live Compose E2E).
  - `S04` (`d963587`) — `ai-engine/` FastAPI skeleton, safe ZIP/GitHub ingestion with secret/build-folder exclusion & redaction, and multi-format parsers.
  - `S05` (`352255f`) — `ai-engine/project_intelligence/` extracting evidence-grounded `ProjectModel` JSON and `/project-model/{zip,github}` endpoints.
  - `S06` (`7c6503d`) — `ai-engine/semantic_rules/unit_rules.py` and `ai-engine/detection/` deterministic `UNIT_MISMATCH` detector (`CANDIDATE` findings with line-level evidence).
  - `S07` (`463b19b`) — RAG indexing & hybrid RRF retrieval (`embeddings/bge_m3.py`, `retrieval/chunker.py`, `vector_store.py`, `bm25_index.py`, `hybrid.py`, `/rag/{index/zip,query}`).
  - `S08` (`8a48528`) — Gemini LLM investigation (`agents/`): query rewriting, prompt-injection guard, structured JSON diagnosis, strict citation validation, `POST /investigate`.
  - `S09` (`be7350f`) — Regression test generation & hardened Docker sandbox execution (`test_generation/`, `neuroaudit-sandbox:latest`, `POST /tests/generate`, `POST /tests/execute-zip`).
  - `S10` (`afd9420`) — Spring Boot API control plane in `backend/neuroaudit-api/` (`Java 17`, Spring Boot `3.3.4`, Spring Security JWT, PostgreSQL + Flyway `V1__initial_schema.sql`, async `AnalysisJobRunner`, per-user isolation, Testcontainers integration tests).
  - `S11` (`100a266`) — React + Vite + Tailwind CSS dashboard in `frontend/` + secret-redacting `/api/projects/{id}/file-content`.
  - `S12` (`008adb5`, tagged `v0.1.0`) — Full-platform `docker-compose.yml`, service Dockerfiles (`ai-engine/Dockerfile`, `backend/neuroaudit-api/Dockerfile`, `frontend/Dockerfile` + `nginx.conf`), `sandbox-builder`, DooD host bind-mount resolution, `scripts/demo_mvp.py`, `docs/screenshots/`, and polished `README.md` (Phase 1 MVP complete).
  - `S13` (`d23153c`; bug branches off `5ed7149`) — Extended `demo/chargesphere/` with `settlement-service`, payment/refund Kafka events, and `docs/domain-rules.md`; extended Java AST/model extraction (`semantics_extractor.py`) and added deterministic `S13a..S13g` detectors (`CURRENCY_MISMATCH`, `TIMEZONE_MISMATCH`, `STATE_TRANSITION_MISMATCH`, `EVENT_ORDERING_VIOLATION`, `IDEMPOTENCY_MISSING`, `RELATIONSHIP_MISMATCH`, `INVARIANT_VIOLATION`) verified with positive (`bug/*` branches) and negative (`main` + rule unit tests) suites (`47 passed`).
  - `S14` (`aa18bce`) — Neo4j knowledge graph (`ai-engine/graph/`: `Service`, `Event`, `Field`, `Unit`, `DatabaseTable`, `API`, `Rule`), strict `project_id` Cypher isolation, multi-hop impact analysis (`/graph/build/*`, `/graph/{project_id}`, `/graph/impact`), and graph-assisted RRF retrieval (`HybridRetriever.search_with_graph`, `/rag/query?expand_graph=true`), verified against both mocked/unit suites (`52 passed`) and live `neo4j:5.25-community` container (`58` nodes, `100` edges).
  - `S15` (`bed75d4`) — Five RAG pipelines (`Code`, `Contract`, `Business`, `Historical`, `Lineage`) via shared `ScopedRagPipeline` + `FivePipelineRagEngine`, deterministic `RagPipelineRouter` (`/rag/route`), lineage chunk synthesis, and non-destructive historical incident indexing (`/rag/index/incidents`, `/rag/query` routed mode) (`56 passed`).
  - `S16` (`55fb2c0`) — Cross-encoder reranker (`BgeCrossEncoderReranker` for `BAAI/bge-reranker-base` + `LocalCrossEncoderReranker`), multi-angle domain `RagQueryRewriter`, line-preserving `ContextualCompressor`, and integrated `AdvancedRagPipeline` (`/rag/rewrite`, `/rag/advanced-query`, flags on `/rag/query`) (`61 passed`).
  - `S17` (`386f7a5`) — Stateful `LangGraphInvestigationWorkflow` (`detect -> rewrite -> retrieve -> expand_graph -> rerank -> diagnose -> generate_test -> verify`) with conditional retry edges (citation-error broadened re-retrieval + sandbox-timeout retry), ordered `TraceStep` log, and `/workflow/investigate-{finding,zip}` (`65 passed`).
  - `S18` (see `[S18]` commit) — Dashboard v2 & Project Health Report: enriched Spring Boot `GET /api/projects/{id}/report` (`healthScore`, `riskLevel`, `verificationRate`, `serviceBreakdown`, `ragTraces`, `recommendations`) + `GET /api/projects/{id}/rag-trace` (with per-user auth), and added React `ServiceDependencyGraph` (SVG topology), `RiskOverviewPanel`, `RagRetrievalTracePanel`, and `ProjectHealthReportPage` with JSON export (Phase 2 complete).
- **Current Phase:** Phase 2 Complete -> Entering Phase 3 (Research Evaluation)
- **Active Branch:** `main` (flagged bug branches on `origin`: `bug/unit-mismatch`, `bug/currency-mismatch`, `bug/timezone-mismatch`, `bug/state-transition`, `bug/event-ordering`, `bug/duplicate-idempotency`, `bug/relationship-mismatch`, `bug/business-invariant`)
- **Remote:** `origin` -> `https://github.com/sriharsha8076/NeuroAudit.git`

## Exact Next Action
Execute **Step S19 (Phase 3 — Research Evaluation)**:
- Populate `benchmark/` (`valid_events/`, `corrupted_events/`, `expected_results/`) with labeled valid and semantically corrupted microservice repositories/event streams covering all 8 semantic bug categories (`UNIT_MISMATCH`, `CURRENCY_MISMATCH`, `TIMEZONE_MISMATCH`, `STATE_TRANSITION_MISMATCH`, `EVENT_ORDERING_VIOLATION`, `IDEMPOTENCY_MISSING`, `RELATIONSHIP_MISMATCH`, `INVARIANT_VIOLATION`).
- Implement `benchmark_runner.py` (or `ai-engine/evaluation/benchmark_runner.py` + top-level wrapper) and verify dataset loading & deterministic execution checks.

## How to Run (Current State — S12 / v0.1.0 Done)
- Start full containerized platform (`docker desktop start` in the same PowerShell session first on Windows):
  ```powershell
  docker desktop start
  docker compose up -d --build
  python scripts/demo_mvp.py
  ```
  Open `http://localhost:5173`.
- Tear down platform:
  ```powershell
  docker compose down
  ```
- Run component test suites:
  - `cd demo\chargesphere; .\mvnw.cmd test` (passes across `charging-service`, `billing-service`, and `settlement-service`)
  - `cd ai-engine; .\.venv\Scripts\python.exe -m pytest -v` (`65 passed`, incl. `S13a..S13g`, S14 Neo4j/impact/graph-RAG, S15 five-pipeline routing, S16 reranker/rewriting/compression, S17 LangGraph agent, and live Docker sandbox)
  - `cd backend\neuroaudit-api; .\mvnw.cmd test` (`2 passed` Testcontainers integration suite incl. `/report` health metrics + `/rag-trace`)
  - `cd frontend; npm test; npm run build` (`1 passed` E2E Dashboard v2 test + `vite build`)

## Environment Variables Needed
See [`.env.example`](../.env.example). Optional `GEMINI_API_KEY` enables LLM diagnosis in `/investigate`; all other Compose variables have safe development defaults.

## Known Issues / Host Toolchain Notes
- Python `3.13.9` (`C:\Users\Harsha\anaconda3\python.exe`) powers `ai-engine\.venv\` (git-ignored) and `scripts/demo_mvp.py`.
- Node `v24.17.0` / npm `11.13.0` power `frontend/`.
- On Windows, run `docker desktop start` in the **same** PowerShell session before running `docker` / `docker compose` / Testcontainers / live sandbox `pytest` tests.
- `mvn` is not on global PATH; use Maven Wrapper (`mvnw.cmd` / `./mvnw`) for Java builds.

## Last Passing Check Command
- `docker desktop start; cd backend\neuroaudit-api; .\mvnw.cmd test` — **`Tests run: 2, Failures: 0, Errors: 0, Skipped: 0`** (`BUILD SUCCESS` in `39.573 s`, covering `/api/projects/{id}/report` health metrics and `/api/projects/{id}/rag-trace` with 403 cross-user isolation).
- `cd frontend; npx tsc --noEmit; npm test; npm run build` — **`1 passed` (`vitest`), `tsc` clean, `vite build` succeeded in `3.35s`** (`dist/index.html`, `dist/assets/index-DmByA1Kw.js`).
- `docker desktop start; cd ai-engine; .\.venv\Scripts\python.exe -m pytest -v` — **`65 passed in 83.53s`** (`0` failed, `0` skipped, unchanged since S17).
