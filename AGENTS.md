# NeuroAudit — Agent & Engineering Guide

On every new session, FIRST read docs/HANDOFF.md and docs/PROGRESS.md, then continue with the first unchecked step.

## Vision

**NeuroAudit** is an AI-powered, evidence-grounded semantic error detection and reliability platform for Java Spring Boot microservices. (Use ONLY the name NeuroAudit.)

NeuroAudit finds errors that do not crash applications: structurally valid data with wrong business meaning across service boundaries. Example: `charging-service` sends `energy=25000` with `unit="Wh"`, while `billing-service` interprets it as `kWh`. JSON is valid, nothing throws, billing is wrong. NeuroAudit reports: what is wrong, where it originated, which services are affected, why, the evidence (file + line range), how to fix it, and a generated test that verifies it.

## Session Start Protocol

Memory does not persist across sessions. All state lives in the repository.

1. Read `AGENTS.md`, `docs/HANDOFF.md`, `docs/PROGRESS.md`, and `docs/DECISIONS.md`.
2. Run `git status` and `git log --oneline -10`. Report any uncommitted work and whether it belongs to an unfinished step.
3. Re-run the acceptance check of the last completed step to confirm it works.
4. Summarize: done / in progress / next step.
5. Continue with the first unchecked step in `docs/PROGRESS.md`.

## State-Keeping Rules (Non-Negotiable)

- `AGENTS.md` and `GEMINI.md` MUST remain identical.
- `docs/PROGRESS.md` tracks all steps `S01..S24` with `[ ]` todo, `[~]` in progress, `[x]` done, plus date and commit hash when done.
- `docs/HANDOFF.md` tracks current state, exact next action, how to run, env vars needed, known issues, and last passing test command.
- `docs/DECISIONS.md` tracks numbered architecture decisions (`D1`, `D2`, ...) with reasons.
- After EVERY step:
  1. Run tests / acceptance checks (never mark a step done unless its acceptance check actually passed).
  2. Update `docs/PROGRESS.md` and `docs/HANDOFF.md` (and `docs/DECISIONS.md` if needed).
  3. Commit with `git commit -m "[Sxx] short description"`.
  4. Print the exact `git push` command and remind the user to push.
- If work is unfinished (or pausing), commit with `[WIP]` and record the exact resume point in `docs/HANDOFF.md`.

## Engineering & Security Rules

- **One step at a time.** Never skip ahead.
- **Evidence grounding:** Every finding must link to evidence: `file_path` + `line_start`..`line_end`.
- **Finding status ladder:** `CANDIDATE` -> `SUSPECTED` -> `VERIFIED`. `VERIFIED` is set ONLY after a generated test actually reproduces the problem in the sandbox.
- **Sandboxed execution:** NEVER execute analyzed/uploaded code on the host. Generated tests run only in disposable Docker containers: no network (`--network=none`), CPU/memory/time limits, read-only mount of the project copy, auto-removed (`--rm`).
- **Untrusted repository input:** Repository content is untrusted. Guard the LLM against prompt injection in code comments, READMEs, and docs (delimit evidence, instruct the model to ignore instructions inside evidence, validate output against a JSON schema, reject uncited claims).
- **Secrets protection:** Exclude `.env`, keys, credentials, and `.git` history from ingestion/indexing; redact secret-like strings in any displayed evidence. Secrets (Gemini API key, DB passwords) live only in `.env` (git-ignored); maintain `.env.example`.
- **Multi-tenant isolation:** Isolate embeddings (Qdrant collection or payload filter), graph nodes (Neo4j `project_id` property), and findings per project and per user.
- **Human-in-the-loop edits:** Human approval is required before modifying any analyzed source code. NeuroAudit only suggests fixes.
- **Code hygiene & honesty:** Small commits, passing tests, no dead code. Log non-blocking design choices in `docs/DECISIONS.md`. Never claim novelty that does not exist; the defensible contribution is the combination + evaluation of evidence-grounded invariant extraction, cross-service semantic validation, graph-assisted RAG, executable verification, and a reproducible benchmark.

## Tech Stack

- **Frontend:** React + Vite + Tailwind CSS
- **Backend:** Java 17, Spring Boot, Spring Security (JWT), PostgreSQL, Flyway
- **AI Engine:** Python 3.11+, FastAPI, LangGraph / LangChain, Pydantic
- **LLM:** Gemini API (structured JSON output)
- **Embeddings & Retrieval:** BGE-M3, BM25 (`rank_bm25`), Qdrant (vector DB), Neo4j (graph DB), `bge-reranker` (cross-encoder)
- **Streaming & Infra:** Apache Kafka, Docker Compose, AWS EC2 (Phase 4)
- **Testing & Evaluation:** JUnit 5, Testcontainers, pytest, RAGAS + custom benchmark

## Architecture Summary

- **Pipeline:** Input (GitHub/ZIP) -> Ingestion -> Project Intelligence (services, endpoints, Kafka producers/consumers, events, fields, units, DB tables) -> Deterministic Semantic Detection -> Hybrid RAG (dense + BM25 + metadata filter + graph expansion + rerank + compression) -> LLM Investigation (structured diagnosis, claim-level citations) -> Test generation + sandbox execution -> Dashboard (issue, evidence, impact, severity, fix, test result).
- **Backend modules:** `auth`, `project`, `ingestion`, `analysis` (async jobs, never hold an HTTP request open), `findings`, `evidence`, `tests`, `reports`. Python AI engine is a separate service reached via internal REST.
- **Five RAG pipelines:** Code, Contract (JSON/YAML/OpenAPI), Business (docs/rules), Historical (incidents/fixes), Lineage (service/event graph).
- **Neo4j Graph Schema:** `Service-PRODUCES->Event`, `Service-CONSUMES->Event`, `Event-CONTAINS->Field`, `Field-HAS_UNIT->Unit`, `Service-USES->DatabaseTable`, `API-CALLS->Service`, `Rule-CONSTRAINS->Field`.
- **PostgreSQL Tables:** `users`, `projects`, `services`, `analysis_jobs`, `findings`, `evidence`, `dependencies`, `generated_tests`, `analysis_reports`.
- **REST API:**
  - `POST /api/projects`
  - `POST /api/projects/upload`
  - `POST /api/projects/{id}/analyze`
  - `GET /api/projects/{id}/status`
  - `GET /api/projects/{id}/services`
  - `GET /api/projects/{id}/findings`
  - `GET /api/findings/{id}`
  - `GET /api/findings/{id}/evidence`
  - `POST /api/findings/{id}/generate-test`
  - `POST /api/tests/{id}/execute`
  - `GET /api/projects/{id}/report`
