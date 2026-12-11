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
  - `S08` (`[S08]` commit) — Gemini LLM investigation (`agents/`): query rewriting (`query_rewriter.py`), prompt-injection sanitization & evidence delimiting (`prompt_guard.py`), structured JSON diagnosis (`what`, `origin`, `impact`, `why`, `fix` with `requires_human_approval=True`, `confidence`) via `google-genai` (`gemini_client.py`), strict claim-level citation validation (`citation_validator.py`), `InvestigationAgent`, and `POST /investigate`.
- **Current Phase:** Phase 1 (MVP)
- **Active Branch:** `main` (`bug/unit-mismatch` pushed on `origin` for buggy ChargeSphere target)
- **Remote:** `origin` -> `https://github.com/sriharsha8076/NeuroAudit.git`

## Exact Next Action
Execute **Step S09**:
- Build **Test generation + sandboxed Docker execution** in `ai-engine/test_generation/`:
  - Generate a regression test (JUnit 5 test for the Java consumer, or pytest contract test) reproducing the `Wh`/`kWh` semantic issue.
  - Run ONLY inside a disposable, resource-limited Docker container (`--rm`, `--network=none`, CPU/memory/time limits, read-only mount of the project copy). NEVER execute analyzed/uploaded code on the host!
  - Set finding status to `VERIFIED` if the generated test reproduces the mismatch in the sandbox, or `SUSPECTED` if it does not.
- **Acceptance check:** `bug/unit-mismatch` -> `VERIFIED`; correct `main` version -> no finding; sandbox security flags verified.

## How to Run (Current State — S08 Done)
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
See [`.env.example`](../.env.example). `GEMINI_API_KEY` and `GEMINI_MODEL` (`gemini-2.5-flash`) are used by `GeminiLLMClient` when `/investigate` runs against the live Gemini API.

## Known Issues / Host Toolchain Notes
- Python `3.13.9` (`C:\Users\Harsha\anaconda3\python.exe`) powers `ai-engine\.venv\` (git-ignored).
- If Docker Desktop is not already running on Windows before invoking `docker` / `docker compose` from a subshell, run `docker desktop start` in the **same** PowerShell command session before running Docker commands.
- `mvn` is not on global PATH; use `demo/chargesphere/mvnw.cmd` (`./mvnw` on Linux/macOS).

## Last Passing Check Command
- `.\.venv\Scripts\python.exe -m pytest` in `ai-engine/` (`27 passed in 34.55s`): verifies schema-valid grounded diagnosis for the ChargeSphere `Wh`/`kWh` bug, prompt-injection sanitization & isolation, rejection of uncited/hallucinated claims (`EvidenceBoundError`), and `GeminiLLMClient` structured schema configuration.
