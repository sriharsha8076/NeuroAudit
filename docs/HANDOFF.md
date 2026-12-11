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
  - `S10` (`[S10]` commit) — Spring Boot API control plane in `backend/neuroaudit-api/` (`Java 17`, Spring Boot `3.3.4`, Spring Security JWT, PostgreSQL + Flyway `V1__initial_schema.sql`, modules `auth`, `project`, `ingestion`, `analysis`, `findings`, `evidence`, `tests`, `reports`, `AiEngineClient`, async `AnalysisJobRunner`, strict per-user ownership isolation, and Testcontainers + `MockWebServer` integration tests).
- **Current Phase:** Phase 1 (MVP)
- **Active Branch:** `main` (`bug/unit-mismatch` pushed on `origin` for buggy ChargeSphere target)
- **Remote:** `origin` -> `https://github.com/sriharsha8076/NeuroAudit.git`

## Exact Next Action
Execute **Step S11**:
- Build **React dashboard** in `frontend/` (`React + Vite + Tailwind CSS`):
  - Login & registration pages storing JWT and authenticating API requests (`VITE_API_BASE_URL`).
  - Project creation / ZIP upload, asynchronous analysis trigger + status polling (`POST /api/projects/{id}/analyze`, `GET /api/projects/{id}/status`).
  - Findings list with severity (`CRITICAL`, `HIGH`, `MEDIUM`, `LOW`) and status (`CANDIDATE`, `SUSPECTED`, `VERIFIED`) badges.
  - Evidence viewer showing `file_path` + highlighted `line_start..line_end`.
  - Diagnosis panel (`what`, `origin`, `impact`, `why`, `fix`, `confidence`, claim citations).
  - Generated test viewer (`UnitMismatchRegressionTest.java` + contract test) + sandbox execution button and execution result panel.
- **Acceptance check:** Manual walkthrough on demo project works; frontend production build (`npm run build`) passes cleanly.

## How to Run (Current State — S10 Done)
- Start PostgreSQL (via root Compose) and verify Spring Boot backend tests (`docker desktop start` in the same PowerShell session first):
  ```powershell
  docker desktop start
  cd backend\neuroaudit-api
  .\mvnw.cmd test
  ```
- Run backend locally against Compose PostgreSQL + AI Engine:
  ```powershell
  docker compose up -d postgres qdrant
  cd backend\neuroaudit-api
  .\mvnw.cmd spring-boot:run
  ```
- Run AI Engine tests and server (from `ai-engine/`):
  ```powershell
  docker desktop start
  cd ai-engine
  .\.venv\Scripts\python.exe -m pytest
  .\.venv\Scripts\python.exe -m uvicorn main:app --host 0.0.0.0 --port 8000
  ```

## Environment Variables Needed
See [`.env.example`](../.env.example). Spring Boot reads `BACKEND_PORT` (`8080`), `POSTGRES_*`, `JWT_SECRET`, `JWT_EXPIRATION_MS`, `AI_ENGINE_URL` (`http://localhost:8000`), `AI_ENGINE_TIMEOUT_SECONDS` (`120`), `NEUROAUDIT_STORAGE_DIR` (`./data/uploads`), and `CORS_ALLOWED_ORIGINS`.

## Known Issues / Host Toolchain Notes
- Python `3.13.9` (`C:\Users\Harsha\anaconda3\python.exe`) powers `ai-engine\.venv\` (git-ignored).
- If Docker Desktop is not already running on Windows before invoking `docker` / `pytest` (live sandbox test) / Testcontainers from a subshell, run `docker desktop start` in the **same** PowerShell command session first.
- `mvn` is not on global PATH; use Maven Wrapper (`mvnw.cmd` / `./mvnw`) for Java builds (`demo/chargesphere` and `backend/neuroaudit-api`).
- `backend/neuroaudit-api/pom.xml` sets `<testcontainers.version>1.21.4</testcontainers.version>` for Docker Engine 29+ (`API >= 1.40`) compatibility.

## Last Passing Check Command
- `.\mvnw.cmd test` in `backend/neuroaudit-api/` with Docker running (`Tests run: 2, Failures: 0, Errors: 0, Skipped: 0` in `NeuroAuditIntegrationTest`): verifies Flyway `V1__initial_schema.sql` + Hibernate `ddl-auto: validate` against `postgres:16-alpine`, JWT auth & conflict/401 checks, project CRUD, ZIP upload validation, non-blocking async analysis via `MockWebServer`, `CANDIDATE -> VERIFIED` and `CANDIDATE -> SUSPECTED` test execution transitions, graceful fallback on `503` LLM unavailability, report aggregation, and strict `403 Forbidden` cross-user isolation across all endpoints.
