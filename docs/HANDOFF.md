# NeuroAudit Handoff State

## Current State
- **Completed Steps:**
  - `S01` (`7c69a27`) — Monorepo scaffold, tracking documents, root configuration.
  - `S02` (`be4ae99`, `ab67bfb`) — `demo/chargesphere/` (`charging-service`, `billing-service`, Kafka `energy.consumed` flow, `cost = kWh x tariff`, unit & `@EmbeddedKafka` tests, Docker Compose E2E verified for `25 kWh` -> `7.50 USD`).
  - `S03` (`abd2a9c` on `bug/unit-mismatch`, tracked on `main` in `[S03]`) — Injected `Wh`/`kWh` semantic mismatch on `bug/unit-mismatch` (`charging-service` emits `25000` with `unit="Wh"`, `billing-service` treats it as `kWh` with no exception -> `7500.00 USD`, proved via `UnitMismatchBugProofTest` and live Compose E2E).
- **Current Phase:** Phase 1 (MVP)
- **Active Branch:** `main` (correct baseline); `bug/unit-mismatch` pushed on `origin` for the buggy ChargeSphere target.
- **Remote:** `origin` -> `https://github.com/sriharsha8076/NeuroAudit.git`

## Exact Next Action
Execute **Step S04**:
- Build `ai-engine/` skeleton (FastAPI, `/health`, config via environment variables).
- Implement repository ingestion (`ZIP` archive and `GitHub URL` clone to an isolated temporary workspace, file filtering, secret `.env`/keys/`.git` and build-folder exclusion).
- Implement parsers (Java via tree-sitter or javaparser-like AST/structural parsing, JSON, YAML, `pom.xml`, OpenAPI, SQL, Markdown).
- **Acceptance check:** `pytest` passes; ingesting `demo/chargesphere` returns a complete file inventory with zero secrets leaked.

## How to Run (Current State — S03 Done)
- Verify baseline (correct `kWh`) ChargeSphere on `main` (from `demo/chargesphere/`):
  ```powershell
  .\mvnw.cmd test
  ```
- Inspect/run the `Wh`/`kWh` bug target:
  ```powershell
  git checkout bug/unit-mismatch
  cd demo/chargesphere
  .\mvnw.cmd test
  ```
- Run live Docker Compose E2E on either `main` or `bug/unit-mismatch`:
  ```powershell
  docker compose -f demo/chargesphere/docker-compose.yml up --build -d --wait
  Invoke-RestMethod -Method Post -Uri http://localhost:8081/api/charging/sessions -ContentType 'application/json' -Body '{"stationId":"ST-01","sessionId":"SESS-25","energy":25}'
  Invoke-RestMethod -Uri http://localhost:8082/api/billing/records/SESS-25
  docker compose -f demo/chargesphere/docker-compose.yml down
  ```

## Environment Variables Needed
See [`.env.example`](../.env.example). ChargeSphere defaults work out of the box without a `.env` file.

## Known Issues / Host Toolchain Notes
- If Docker Desktop is not already running on Windows before invoking `docker compose` from a subshell, run `docker desktop start` in the **same** PowerShell command session before `docker compose ...`.
- `mvn` is not on global PATH; use `demo/chargesphere/mvnw.cmd` (`./mvnw` on Linux/macOS).
- **Action needed for `S04`:** `python` (`3.11+`) is **not** yet installed on PATH on the Windows host (only Windows Store stub). Install Python 3.11+ (or verify a Python container/venv strategy) before executing `S04` `pytest` checks.

## Last Passing Check Command
- On `bug/unit-mismatch` (`abd2a9c`): `.\mvnw.cmd clean test package` (`charging-service` `5/5`, `billing-service` `4/4` including `UnitMismatchBugProofTest`) and live Docker Compose E2E (`POST /api/charging/sessions` `energy: 25` -> `energy: 25000, unit: "Wh"` -> `billing-service` logged `cost=7500.00 USD` with no exception).
- On `main`: `.\mvnw.cmd test` in `demo/chargesphere/` (`charging-service` `5/5`, `billing-service` `3/3`, `BUILD SUCCESS`).
