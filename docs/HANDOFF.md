# NeuroAudit Handoff State

## Current State
- **Completed Step:** `S01` — Monorepo scaffold, tracking documents, root configuration, Git initialization, and initial commit.
- **Current Phase:** Phase 1 (MVP)
- **Active Branch:** `main`
- **Remote:** `origin` -> `https://github.com/sriharsha8076/NeuroAudit.git`

## Exact Next Action
Execute **Step S02**:
- Build `demo/chargesphere/` with two Java 17 Spring Boot microservices:
  - `charging-service` (Kafka producer to topic `energy.consumed`)
  - `billing-service` (Kafka consumer from topic `energy.consumed`)
- Define JSON event schema `(stationId, sessionId, energy, unit, timestamp)`.
- Implement billing calculation `cost = kWh x tariff` (CORRECT version).
- Add Compose configuration to run Kafka + both services.
- **Acceptance check:** Send an event with `25 kWh`, verify `billing-service` logs the correct billed amount, and verify JUnit 5 unit tests pass.

## How to Run (Current State — S01)
- Validate infrastructure Docker Compose config:
  ```powershell
  docker compose config
  ```
- Copy `.env.example` to `.env` before starting any stateful services in later steps.

## Environment Variables Needed
See [`.env.example`](../.env.example) for the complete list (`GEMINI_API_KEY`, `POSTGRES_*`, `JWT_SECRET`, `QDRANT_*`, `NEO4J_*`, `KAFKA_BOOTSTRAP_SERVERS`, `SANDBOX_*`, `VITE_API_BASE_URL`). No `.env` file is required yet for `S01`.

## Known Issues / Host Toolchain Notes
Observed on Windows host (`D:\NeuroAudit`) during `S01`:
- `git` (`2.55.0.windows.3`), `java` (`17.0.12`), `node` (`v24.17.0`), and `docker` (`29.7.2`) are available on PATH.
- `mvn` (Maven) is **not** installed globally on PATH — include Maven Wrapper (`mvnw` / `mvnw.cmd`) or use a Maven Docker image when building Java services in `S02` / `S10`.
- `python` (`3.11+`) is **not** yet installed on PATH (Windows Store alias only) — will need Python 3.11+ installed (or Dockerized/venv setup) before starting `S04`.

## Last Passing Check Command
- `docker compose config --quiet` (exit code 0) and directory/tracking verification in `S01`.
