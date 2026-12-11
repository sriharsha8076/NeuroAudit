# NeuroAudit Handoff State

## Current State
- **Completed Steps:**
  - `S01` (`7c69a27`) — Monorepo scaffold, tracking documents, root configuration.
  - `S02` (`be4ae99`, `ab67bfb`) — `demo/chargesphere/` (`charging-service`, `billing-service`, Kafka `energy.consumed` flow, `cost = kWh x tariff`, unit & `@EmbeddedKafka` tests, Docker Compose E2E verified for `25 kWh` -> `7.50 USD`).
  - `S03` (`abd2a9c` on `bug/unit-mismatch`, `fda819b` on `main`) — Injected `Wh`/`kWh` semantic mismatch on `bug/unit-mismatch` (`25000` `"Wh"` -> `7500.00 USD` with no exception, proved via `UnitMismatchBugProofTest` and live Compose E2E).
  - `S04` (`[S04]` commit) — `ai-engine/` FastAPI skeleton (`/health`, `/ingest/zip`, `/ingest/github`, Pydantic env `Settings`), safe repository ingestion (ZIP Zip-Slip/symlink/bomb guards, validated GitHub shallow clone with `.git` removal, secret-file and build-folder exclusion, syntax-safe secret redaction), and parsers (`tree-sitter-java`, `defusedxml` `pom.xml`, `PyYAML` line-mapped YAML, JSON/JSON Schema, OpenAPI, SQL DDL, Markdown), verified with `pytest` (`12/12` passing) and `demo/chargesphere` ingestion (`26` included files, `3` excluded build artifacts, zero parse errors, zero secrets leaked).
- **Current Phase:** Phase 1 (MVP)
- **Active Branch:** `main` (`bug/unit-mismatch` pushed on `origin` for buggy ChargeSphere target)
- **Remote:** `origin` -> `https://github.com/sriharsha8076/NeuroAudit.git`

## Exact Next Action
Execute **Step S05**:
- Build **Project Intelligence** in `ai-engine/`:
  - Detect services (from `pom.xml`/modules), REST endpoints, Kafka producers/consumers (`KafkaTemplate`, `@KafkaListener`), event classes, fields, units (from schema, constants, field names, comments), and DB tables.
  - Produce an internal project model JSON where every extracted fact links to `file_path` + `line_start`..`line_end`.
- **Acceptance check:** Project model for `demo/chargesphere` lists both services (`charging-service`, `billing-service`), the `energy.consumed` topic, the producer -> consumer link, and the `energy` field with its unit on each side (on both `main` and `bug/unit-mismatch`).

## How to Run (Current State — S04 Done)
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
See [`.env.example`](../.env.example). `ai-engine` reads `AI_ENGINE_HOST`, `AI_ENGINE_PORT`, `GEMINI_API_KEY`, `QDRANT_*`, `NEO4J_*`, `MAX_*` from environment or `.env`, and works with defaults for local ingestion/parsing tests.

## Known Issues / Host Toolchain Notes
- Python `3.13.9` (`C:\Users\Harsha\anaconda3\python.exe`) powers the isolated virtual environment at `ai-engine\.venv\` (git-ignored). Recreate with `python -m venv ai-engine\.venv` + `pip install -r ai-engine\requirements.txt`.
- If Docker Desktop is not already running on Windows before invoking `docker compose` from a subshell, run `docker desktop start` in the **same** PowerShell command session before `docker compose ...`.
- `mvn` is not on global PATH; use `demo/chargesphere/mvnw.cmd` (`./mvnw` on Linux/macOS).

## Last Passing Check Command
- `.\.venv\Scripts\python.exe -m pytest` in `ai-engine/` (`12 passed in 7.03s`) and `ingest_directory(Path('../demo/chargesphere'))` (`26` included files parsed cleanly with `parse_error=None`, `3` build artifacts excluded, `0` secrets leaked).
