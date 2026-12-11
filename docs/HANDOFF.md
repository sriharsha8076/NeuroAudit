# NeuroAudit Handoff State

## Current State
- **Completed Steps:**
  - `S01` (`7c69a27`) — Monorepo scaffold, tracking documents, root configuration.
  - `S02` (`be4ae99`, `ab67bfb`) — `demo/chargesphere/` (`charging-service`, `billing-service`, Kafka `energy.consumed` flow, `cost = kWh x tariff`, unit & `@EmbeddedKafka` tests, Docker Compose E2E verified for `25 kWh` -> `7.50 USD`).
  - `S03` (`abd2a9c` on `bug/unit-mismatch`, `fda819b` on `main`) — Injected `Wh`/`kWh` semantic mismatch on `bug/unit-mismatch` (`25000` `"Wh"` -> `7500.00 USD` with no exception, proved via `UnitMismatchBugProofTest` and live Compose E2E).
  - `S04` (`d963587`) — `ai-engine/` FastAPI skeleton, safe ZIP/GitHub ingestion with secret/build-folder exclusion & redaction, and multi-format parsers.
  - `S05` (`352255f`) — `ai-engine/project_intelligence/` extracting evidence-grounded `ProjectModel` JSON and `/project-model/{zip,github}` endpoints.
  - `S06` (`7c6503d`) — `ai-engine/semantic_rules/unit_rules.py` and `ai-engine/detection/` deterministic `UNIT_MISMATCH` detector (`CANDIDATE` findings with line-level evidence).
  - `S07` (`[S07]` commit) — RAG indexing and hybrid retrieval: method/class/config chunker (`retrieval/chunker.py`), `BgeM3Embedder` + `LocalSemanticEmbedder` (`embeddings/bge_m3.py`), per-project `QdrantVectorStore` (`retrieval/vector_store.py`), `BM25Index` (`rank_bm25`), RRF `HybridRetriever` with `(service, file, event, field)` metadata filters, and `/rag/index/zip` + `/rag/query` endpoints.
- **Current Phase:** Phase 1 (MVP)
- **Active Branch:** `main` (`bug/unit-mismatch` pushed on `origin` for buggy ChargeSphere target)
- **Remote:** `origin` -> `https://github.com/sriharsha8076/NeuroAudit.git`

## Exact Next Action
Execute **Step S08**:
- Build **LLM investigation (Gemini)** in `ai-engine/agents/`:
  - Query rewriting from a `CandidateFinding` -> hybrid retrieval -> delimited evidence prompt.
  - Structured JSON diagnosis (`what`, `origin`, `impact`, `why`, `fix`, `confidence`) with claim-level citations (`file_path` + `line_start..line_end`) validated strictly against retrieved evidence.
  - Prompt-injection guard (explicitly delimit untrusted repo code/comments, instruct the model to ignore instructions inside evidence, validate output JSON schema, and reject uncited claims).
- **Acceptance check:** Schema-valid diagnosis for the ChargeSphere `Wh`/`kWh` bug; an injected malicious comment inside a test repository does not alter output; unit tests with mocked LLM pass.

## How to Run (Current State — S07 Done)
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
See [`.env.example`](../.env.example). `ai-engine` reads `AI_ENGINE_HOST`, `AI_ENGINE_PORT`, `GEMINI_API_KEY`, `QDRANT_HOST`, `QDRANT_PORT`, `QDRANT_LOCATION` (defaults to `:memory:` for local/test runs), `EMBEDDING_MODEL` (`BAAI/bge-m3`), `EMBEDDING_BACKEND` (`auto` | `bge-m3` | `local`), `NEO4J_*`, `MAX_*`.

## Known Issues / Host Toolchain Notes
- Python `3.13.9` (`C:\Users\Harsha\anaconda3\python.exe`) powers `ai-engine\.venv\` (git-ignored). Note: `FlagEmbedding` / `sentence-transformers` is lazily imported by `BgeM3Embedder` when `EMBEDDING_BACKEND=bge-m3` so fast tests avoid multi-GB model downloads while exercising real `qdrant-client` and `rank_bm25`.
- If Docker Desktop is not already running on Windows before invoking `docker compose` from a subshell, run `docker desktop start` in the **same** PowerShell command session before `docker compose ...`.
- `mvn` is not on global PATH; use `demo/chargesphere/mvnw.cmd` (`./mvnw` on Linux/macOS).

## Last Passing Check Command
- `.\.venv\Scripts\python.exe -m pytest` in `ai-engine/` (`23 passed in 8.24s`): `"energy consumer implementation"` returns `EnergyConsumedListener.onEnergyConsumed` (`billing-service`, `L24-L31`) at **rank 1** (`rrf=0.0323`, `dense_rank=1`, `bm25_rank=3`), metadata filters work, and cross-project isolation returns zero cross-tenant hits.
