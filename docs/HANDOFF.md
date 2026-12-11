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
  - `S09` (`[S09]` commit) — Regression test generation & hardened Docker sandbox execution (`test_generation/generator.py`, `sandbox.py`, `Dockerfile.sandbox` -> `neuroaudit-sandbox:latest`, `POST /tests/generate`, `POST /tests/execute-zip`). Live `--network=none --read-only` Docker sandbox verified `bug/unit-mismatch` -> `VERIFIED` (`7500.0 != 7.5`), patched consumer -> `SUSPECTED`, and `main` -> `0` findings.
- **Current Phase:** Phase 1 (MVP)
- **Active Branch:** `main` (`bug/unit-mismatch` pushed on `origin` for buggy ChargeSphere target)
- **Remote:** `origin` -> `https://github.com/sriharsha8076/NeuroAudit.git`

## Exact Next Action
Execute **Step S10**:
- Build **Spring Boot backend** in `backend/neuroaudit-api/` (`Java 17`, Spring Boot `3.3.4`, Spring Security JWT, PostgreSQL + Flyway, modules `auth`, `project`, `ingestion`, `analysis`, `findings`, `evidence`, `tests`, `reports`):
  - Flyway migrations for all tables: `users`, `projects`, `services`, `analysis_jobs`, `findings`, `evidence`, `dependencies`, `generated_tests`, `analysis_reports`.
  - Register / login endpoints with JWT authentication.
  - Project CRUD + ZIP upload + async analysis job execution (`POST /api/projects/{id}/analyze`, `GET /api/projects/{id}/status`) calling the Python AI Engine over internal REST.
  - Endpoints for services, findings, evidence, test generation (`POST /api/findings/{id}/generate-test`), test execution (`POST /api/tests/{id}/execute`), and strict per-user authorization.
- **Acceptance check:** Integration tests (Testcontainers PostgreSQL + MockWebServer / mocked AI engine) cover full API flow and confirm another user cannot access my project (`403` / `404`).

## How to Run (Current State — S09 Done)
- Build hardened sandbox image (requires Docker):
  ```powershell
  docker build -t neuroaudit-sandbox:latest -f ai-engine/test_generation/Dockerfile.sandbox ai-engine/test_generation
  ```
- Run AI Engine tests (start Docker Desktop in the same session for the live sandbox test):
  ```powershell
  docker desktop start
  cd ai-engine
  .\.venv\Scripts\python.exe -m pytest
  ```
- Start AI Engine FastAPI server locally (from `ai-engine/`):
  ```powershell
  .\.venv\Scripts\python.exe -m uvicorn main:app --host 0.0.0.0 --port 8000
  ```

## Environment Variables Needed
See [`.env.example`](../.env.example). Sandbox execution uses `SANDBOX_IMAGE` (`neuroaudit-sandbox:latest`), `SANDBOX_TIMEOUT_SECONDS` (`60`), `SANDBOX_MEMORY_LIMIT` (`512m`), `SANDBOX_CPU_LIMIT` (`1.0`).

## Known Issues / Host Toolchain Notes
- Python `3.13.9` (`C:\Users\Harsha\anaconda3\python.exe`) powers `ai-engine\.venv\` (git-ignored).
- If Docker Desktop is not already running on Windows before invoking `docker` / `pytest` (live sandbox test) / Testcontainers from a subshell, run `docker desktop start` in the **same** PowerShell command session first.
- `mvn` is not on global PATH; use Maven Wrapper (`mvnw.cmd` / `./mvnw`) for Java builds (`demo/chargesphere` and upcoming `backend/neuroaudit-api`).

## Last Passing Check Command
- `.\.venv\Scripts\python.exe -m pytest` in `ai-engine/` with Docker running (`31 passed in 16.48s`): confirms `bug/unit-mismatch` -> `VERIFIED` (`actual_bill=7500.0`, `expected_bill=7.5` inside `--network=none --read-only` `neuroaudit-sandbox:latest`), patched consumer -> `SUSPECTED`, `main` -> `0` findings, and all sandbox security flags verified.
