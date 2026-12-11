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
  - `S11` (`[S11]` commit) — React + Vite + Tailwind CSS dashboard in `frontend/` (`AuthScreen`, `ProjectUploadModal`, `ProjectOverviewBar`, `FindingsList`, `EvidenceViewer` with `GET /api/projects/{id}/file-content` + `SecretSanitizer`, `DiagnosisPanel` with clickable citation jumps & human-approval banner, `TestSandboxPanel`, Vitest suite + Vite production build).
- **Current Phase:** Phase 1 (MVP)
- **Active Branch:** `main` (`bug/unit-mismatch` pushed on `origin` for buggy ChargeSphere target)
- **Remote:** `origin` -> `https://github.com/sriharsha8076/NeuroAudit.git`

## Exact Next Action
Execute **Step S12**:
- Deliver **MVP end-to-end demo script + README with screenshots + `docker-compose up` for the whole platform**, and tag **`v0.1.0`**:
  - Add container Dockerfiles (`ai-engine/Dockerfile`, `backend/neuroaudit-api/Dockerfile`, `frontend/Dockerfile` with Nginx `/api` proxy) and wire full-platform services into root `docker-compose.yml` (with Docker socket/sandbox env wiring for `ai-engine` and health checks).
  - Add an automated reproducible demo script (e.g. `scripts/demo-mvp.ps1` / `scripts/demo-mvp.sh` or Python helper) that packages `demo/chargesphere` from `bug/unit-mismatch`, registers/authenticates, uploads the ZIP, runs analysis, generates & executes the sandbox test, and confirms the `VERIFIED` finding.
  - Capture or generate walkthrough screenshots in `docs/screenshots/` and document setup + walkthrough in `README.md`.
  - Tag `v0.1.0` after acceptance check passes.
- **Acceptance check:** Fresh clone -> `docker compose up` -> upload demo bug ZIP -> `VERIFIED` finding on dashboard.

## How to Run (Current State — S11 Done)
- Frontend unit/UI tests and production build (from `frontend/`):
  ```powershell
  cd frontend
  npm test
  npm run build
  ```
- Start full local dev stack:
  ```powershell
  docker desktop start
  docker compose up -d postgres qdrant
  # Terminal 1 (ai-engine):
  cd ai-engine; .\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
  # Terminal 2 (backend):
  cd backend\neuroaudit-api; .\mvnw.cmd spring-boot:run
  # Terminal 3 (frontend):
  cd frontend; npm run dev
  ```
  Open `http://localhost:5173`.
- Backend Testcontainers suite (from `backend/neuroaudit-api/`):
  ```powershell
  docker desktop start
  cd backend\neuroaudit-api
  .\mvnw.cmd test
  ```

## Environment Variables Needed
See [`.env.example`](../.env.example). Frontend uses `VITE_API_BASE_URL` (defaults to `/api` via Vite proxy during local dev).

## Known Issues / Host Toolchain Notes
- Python `3.13.9` (`C:\Users\Harsha\anaconda3\python.exe`) powers `ai-engine\.venv\` (git-ignored).
- Node `v24.17.0` / npm `11.13.0` power `frontend/`.
- If Docker Desktop is not already running on Windows before invoking `docker` / `pytest` (live sandbox test) / Testcontainers from a subshell, run `docker desktop start` in the **same** PowerShell command session first.
- `mvn` is not on global PATH; use Maven Wrapper (`mvnw.cmd` / `./mvnw`) for Java builds (`demo/chargesphere` and `backend/neuroaudit-api`).
- Live Chrome DevTools browser automation requires Chrome running with remote debugging enabled (`chrome://inspect/#remote-debugging`); full-stack E2E walkthrough on `chargesphere-bug.zip` was executed live via `http://localhost:5173/api` (Vite proxy -> Spring Boot -> Postgres -> AI Engine -> `neuroaudit-sandbox:latest`).

## Last Passing Check Command
- `cd frontend; npm test; npm run build` (`1 passed` in `Dashboard.test.tsx`; `tsc -b && vite build` succeeded with `dist/` built in `9.06s`) and `cd backend\neuroaudit-api; .\mvnw.cmd test` (`Tests run: 2, Failures: 0, Errors: 0, Skipped: 0`). Plus live full-stack walkthrough through Vite proxy `http://localhost:5173/api` on `chargesphere-bug.zip` (`CANDIDATE -> VERIFIED` in `neuroaudit-sandbox:latest`, evidence `BillingRecord.java:L9-L18`).
