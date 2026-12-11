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
  - `S13` (see `[S13]` commit; bug branches off `5ed7149`) — Extended `demo/chargesphere/` with `settlement-service`, payment/refund Kafka events, and `docs/domain-rules.md`; extended Java AST/model extraction (`semantics_extractor.py`) and added deterministic `S13a..S13g` detectors (`CURRENCY_MISMATCH`, `TIMEZONE_MISMATCH`, `STATE_TRANSITION_MISMATCH`, `EVENT_ORDERING_VIOLATION`, `IDEMPOTENCY_MISSING`, `RELATIONSHIP_MISMATCH`, `INVARIANT_VIOLATION`) verified with positive (`bug/*` branches) and negative (`main` + rule unit tests) suites (`47 passed`).
- **Current Phase:** Phase 2 — Depth (`S13` Complete -> Next `S14`)
- **Active Branch:** `main` (flagged bug branches on `origin`: `bug/unit-mismatch`, `bug/currency-mismatch`, `bug/timezone-mismatch`, `bug/state-transition`, `bug/event-ordering`, `bug/duplicate-idempotency`, `bug/relationship-mismatch`, `bug/business-invariant`)
- **Remote:** `origin` -> `https://github.com/sriharsha8076/NeuroAudit.git`

## Exact Next Action
Execute **Step S14 (Phase 2 — Depth)**:
- Build the Neo4j knowledge graph (`Service-PRODUCES->Event`, `Service-CONSUMES->Event`, `Event-CONTAINS->Field`, `Field-HAS_UNIT->Unit`, `Service-USES->DatabaseTable`, `API-CALLS->Service`, `Rule-CONSTRAINS->Field`) from `ProjectModel`, strictly isolated per `project_id`.
- Implement graph-assisted retrieval and impact analysis (`"which services/APIs/data are affected"`).
- Verify against `demo/chargesphere` (`charging-service`, `billing-service`, `settlement-service`) and run acceptance checks.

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
  - `cd ai-engine; .\.venv\Scripts\python.exe -m pytest -v` (`47 passed`, incl. `S13a..S13g` positive/negative suite + live Docker sandbox)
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
- `cd demo\chargesphere; .\mvnw.cmd test` (`BUILD SUCCESS` across `charging-service`, `billing-service`, `settlement-service`).
- `docker desktop start; cd ai-engine; .\.venv\Scripts\python.exe -m pytest -v` — `47 passed in 45.13s` (including all `S13a..S13g` positive/negative tests, clean `main` zero-finding check, `/detect/zip` coverage across all 7 `bug/*` branches, and live `neuroaudit-sandbox:latest` verification).
