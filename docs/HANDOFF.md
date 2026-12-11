# NeuroAudit Handoff State

## Current State
- **Completed Steps:**
  - `S01` (`7c69a27`) — Monorepo scaffold, tracking documents, root configuration.
  - `S02` (`be4ae99`, `ab67bfb`) — `demo/chargesphere/` (`charging-service`, `billing-service`, Kafka `energy.consumed` flow, `cost = kWh x tariff`, unit & `@EmbeddedKafka` tests, Docker Compose E2E verified for `25 kWh` -> `7.50 USD`).
  - `S03` (`abd2a9c` on `bug/unit-mismatch`, `fda819b` on `main`) — Injected `Wh`/`kWh` semantic mismatch on `bug/unit-mismatch` (`25000` `"Wh"` -> `7500.00 USD` with no exception, proved via `UnitMismatchBugProofTest` and live Compose E2E).
  - `S04` (`d963587`) — `ai-engine/` FastAPI skeleton, safe ZIP/GitHub ingestion with secret/build-folder exclusion & redaction, and multi-format parsers (`tree-sitter-java`, `defusedxml` `pom.xml`, YAML, JSON/JSON Schema, OpenAPI, SQL DDL, Markdown).
  - `S05` (`[S05]` commit) — `ai-engine/project_intelligence/` extracting evidence-grounded `ProjectModel` JSON (`services`, `endpoints`, `events`, `kafka_producers`, `kafka_consumers`, `event_links`, `database_tables`, `api_calls`, `business_rules`) plus `/project-model/zip` and `/project-model/github` FastAPI endpoints.
- **Current Phase:** Phase 1 (MVP)
- **Active Branch:** `main` (`bug/unit-mismatch` pushed on `origin` for buggy ChargeSphere target)
- **Remote:** `origin` -> `https://github.com/sriharsha8076/NeuroAudit.git`

## Exact Next Action
Execute **Step S06**:
- Build **Deterministic unit-mismatch detector** in `ai-engine/detection/` (and `ai-engine/semantic_rules/`):
  - Compare producer-declared/emitted unit vs consumer-assumed unit across `ProjectModel.event_links`.
  - Output `CANDIDATE` finding `{category, severity, services, event, field, evidence[]}` with line-level evidence from both sides.
- **Acceptance check:** Fires on `bug/unit-mismatch` (`Wh` vs `kWh`) and stays silent on `main` (`kWh` vs `kWh`), with unit tests for both.

## How to Run (Current State — S05 Done)
- Run AI Engine tests (from `ai-engine/`):
  ```powershell
  .\.venv\Scripts\python.exe -m pytest
  ```
- Start AI Engine FastAPI server locally (from `ai-engine/`):
  ```powershell
  .\.venv\Scripts\python.exe -m uvicorn main:app --host 0.0.0.0 --port 8000
  ```
- Run ChargeSphere Java/Kafka tests (from `demo/chargesphere/`):
  ```powershell
  .\mvnw.cmd test
  ```

## Environment Variables Needed
See [`.env.example`](../.env.example). `ai-engine` reads `AI_ENGINE_HOST`, `AI_ENGINE_PORT`, `GEMINI_API_KEY`, `QDRANT_*`, `NEO4J_*`, `MAX_*` from environment or `.env`, and works with defaults for local ingestion, parsing, and Project Intelligence tests.

## Known Issues / Host Toolchain Notes
- Python `3.13.9` (`C:\Users\Harsha\anaconda3\python.exe`) powers the isolated virtual environment at `ai-engine\.venv\` (git-ignored). Recreate with `python -m venv ai-engine\.venv` + `pip install -r ai-engine\requirements.txt`.
- If Docker Desktop is not already running on Windows before invoking `docker compose` from a subshell, run `docker desktop start` in the **same** PowerShell command session before `docker compose ...`.
- `mvn` is not on global PATH; use `demo/chargesphere/mvnw.cmd` (`./mvnw` on Linux/macOS).

## Last Passing Check Command
- `.\.venv\Scripts\python.exe -m pytest` in `ai-engine/` (`15 passed in 4.42s`): confirms ChargeSphere `ProjectModel` lists `charging-service` (`:8081`) and `billing-service` (`:8082`), `energy.consumed` producer->consumer link, `energy` unit `kWh`/`kWh` on `main`, and `Wh`/`kWh` on `bug/unit-mismatch` via `/project-model/zip`.
