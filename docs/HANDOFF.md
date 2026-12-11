# NeuroAudit Handoff State

## Current State
- **Completed Steps:**
  - `S01` (`7c69a27`) — Monorepo scaffold, tracking documents, root configuration.
  - `S02` (`be4ae99`, `ab67bfb`) — `demo/chargesphere/` (`charging-service`, `billing-service`, Kafka `energy.consumed` flow, `cost = kWh x tariff`, unit & `@EmbeddedKafka` tests, Docker Compose E2E verified for `25 kWh` -> `7.50 USD`).
  - `S03` (`abd2a9c` on `bug/unit-mismatch`, `fda819b` on `main`) — Injected `Wh`/`kWh` semantic mismatch on `bug/unit-mismatch` (`25000` `"Wh"` -> `7500.00 USD` with no exception, proved via `UnitMismatchBugProofTest` and live Compose E2E).
  - `S04` (`d963587`) — `ai-engine/` FastAPI skeleton, safe ZIP/GitHub ingestion with secret/build-folder exclusion & redaction, and multi-format parsers (`tree-sitter-java`, `defusedxml` `pom.xml`, YAML, JSON/JSON Schema, OpenAPI, SQL DDL, Markdown).
  - `S05` (`352255f`) — `ai-engine/project_intelligence/` extracting evidence-grounded `ProjectModel` JSON and `/project-model/{zip,github}` endpoints.
  - `S06` (`[S06]` commit) — `ai-engine/semantic_rules/unit_rules.py` and `ai-engine/detection/` (`detect_unit_mismatches`, `run_deterministic_detection`, `/detect/{project-model,zip,github}` endpoints) producing `CANDIDATE` findings with line-level evidence on `bug/unit-mismatch` and staying silent on `main`.
- **Current Phase:** Phase 1 (MVP)
- **Active Branch:** `main` (`bug/unit-mismatch` pushed on `origin` for buggy ChargeSphere target)
- **Remote:** `origin` -> `https://github.com/sriharsha8076/NeuroAudit.git`

## Exact Next Action
Execute **Step S07**:
- Build **RAG indexing and hybrid retrieval** in `ai-engine/embeddings/` and `ai-engine/retrieval/`:
  - Chunking (code by method/class, config by key block).
  - BGE-M3 embeddings (`BAAI/bge-m3`, with clean abstraction/testable embedder + real/local verification).
  - Qdrant storage with strict per-project namespace/payload filter isolation.
  - BM25 (`rank_bm25`) lexical index + Reciprocal Rank Fusion (RRF) hybrid retrieval.
  - Metadata filters (`service`, `file`, `event`, `field`).
- **Acceptance check:** Query `"energy consumer implementation"` returns `billing-service` listener code (`EnergyConsumedListener`) in the top 3; project isolation test passes.

## How to Run (Current State — S06 Done)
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
See [`.env.example`](../.env.example). `ai-engine` reads `AI_ENGINE_HOST`, `AI_ENGINE_PORT`, `GEMINI_API_KEY`, `QDRANT_*`, `NEO4J_*`, `MAX_*` from environment or `.env`.

## Known Issues / Host Toolchain Notes
- Python `3.13.9` (`C:\Users\Harsha\anaconda3\python.exe`) powers the isolated virtual environment at `ai-engine\.venv\` (git-ignored).
- If Docker Desktop is not already running on Windows before invoking `docker compose` from a subshell, run `docker desktop start` in the **same** PowerShell command session before `docker compose ...`.
- `mvn` is not on global PATH; use `demo/chargesphere/mvnw.cmd` (`./mvnw` on Linux/macOS).

## Last Passing Check Command
- `.\.venv\Scripts\python.exe -m pytest` in `ai-engine/` (`18 passed in 5.89s`): verifies `UNIT_MISMATCH` (`CANDIDATE`, `CRITICAL`, `Wh` vs `kWh`, `1000.0x`, 14 evidence spans) fires on `bug/unit-mismatch` and produces `0` findings on `main`.
