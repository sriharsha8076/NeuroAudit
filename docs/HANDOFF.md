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
  - `S12` (`[S12]` commit, tagged `v0.1.0`) — Full-platform `docker-compose.yml`, service Dockerfiles (`ai-engine/Dockerfile`, `backend/neuroaudit-api/Dockerfile`, `frontend/Dockerfile` + `nginx.conf`), `sandbox-builder`, DooD host bind-mount resolution, `scripts/demo_mvp.py`, `docs/screenshots/`, and polished `README.md` (Phase 1 MVP complete).
- **Current Phase:** Phase 1 Complete (`v0.1.0`) -> Entering Phase 2 (Depth)
- **Active Branch:** `main` (`bug/unit-mismatch` on `origin` for buggy ChargeSphere target)
- **Remote:** `origin` -> `https://github.com/sriharsha8076/NeuroAudit.git`

## Exact Next Action
Execute **Step S13 (Phase 2 — Depth)** starting with **S13a** (or extending `demo/` with a settlement service and payment events as noted in `docs/PROGRESS.md`):
- Build semantic detectors with positive and negative tests and `CANDIDATE` evidence across:
  - `S13a` currency (rupees vs paise)
  - `S13b` timestamp/timezone
  - `S13c` state-transition (state machines)
  - `S13d` event-ordering
  - `S13e` duplicate/idempotency
  - `S13f` relationship (payment references wrong session)
  - `S13g` business-invariant (`refund <= captured`)
- Extend `demo/chargesphere` with a `settlement-service` and payment events hosting these semantic bugs on dedicated flagged branches.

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
  - `cd ai-engine; .\.venv\Scripts\python.exe -m pytest` (`32 passed`)
  - `cd backend\neuroaudit-api; .\mvnw.cmd test` (`2 passed` Testcontainers integration suite)
  - `cd frontend; npm test; npm run build` (`1 passed` + `vite build`)

## Environment Variables Needed
See [`.env.example`](../.env.example). Optional `GEMINI_API_KEY` enables LLM diagnosis in `/investigate`; all other Compose variables have safe development defaults.

## Known Issues / Host Toolchain Notes
- Python `3.13.9` (`C:\Users\Harsha\anaconda3\python.exe`) powers `ai-engine\.venv\` (git-ignored) and `scripts/demo_mvp.py`.
- Node `v24.17.0` / npm `11.13.0` power `frontend/`.
- On Windows, run `docker desktop start` in the **same** PowerShell session before running `docker` / `docker compose` / Testcontainers / live sandbox `pytest` tests.
- `mvn` is not on global PATH; use Maven Wrapper (`mvnw.cmd` / `./mvnw`) for Java builds.

## Last Passing Check Command
- `docker desktop start; docker compose up -d --build; C:\Users\Harsha\anaconda3\python.exe scripts/demo_mvp.py; docker compose down` — built all containers (`sandbox-builder`, `ai-engine`, `neuroaudit-api`, `frontend`, `postgres`, `qdrant`, `neo4j`, `kafka`), registered user, uploaded `chargesphere-bug.zip`, polled async analysis (`2` services, `1` `CRITICAL` finding), verified `file-content` (`BillingRecord.java:L9-L18`), generated tests, and reproduced the bug inside `--network=none --read-only` `neuroaudit-sandbox:latest` (`VERIFIED`, `verifiedFindings=1 / totalFindings=1`).
- Also verified after edits: `ai-engine` pytest (`32 passed`), `frontend` Vitest (`1 passed`) + `npm run build` (`dist/` in `3.65s`), and `neuroaudit-api` Testcontainers (`2 passed`).
