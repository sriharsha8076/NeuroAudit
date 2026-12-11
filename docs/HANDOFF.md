# NeuroAudit Handoff State

## Current State
- **Completed Step:** `S01` (`7c69a27`) — Monorepo scaffold, tracking documents, root configuration.
- **In-Progress Step:** `S02` (`[WIP]`) — `demo/chargesphere/` (`charging-service`, `billing-service`, Maven Wrapper, JUnit 5 + `@EmbeddedKafka` tests, Dockerfiles, and `demo/chargesphere/docker-compose.yml`).
- **Current Phase:** Phase 1 (MVP)
- **Active Branch:** `main`
- **Remote:** `origin` -> `https://github.com/sriharsha8076/NeuroAudit.git`

## Exact Next Action
Finish **Step S02** acceptance check once **Docker Desktop** is running on the Windows host:
1. Run `demo/chargesphere/docker-compose.yml` (`Kafka` + `charging-service` + `billing-service`):
   ```powershell
   docker compose -f demo/chargesphere/docker-compose.yml up --build -d --wait
   ```
2. Send a `25 kWh` session event and verify `billing-service` logs and stores `totalCost = 7.50 USD` (`25 * 0.30`):
   ```powershell
   Invoke-RestMethod -Method Post -Uri http://localhost:8081/api/charging/sessions -ContentType 'application/json' -Body '{"stationId":"ST-01","sessionId":"SESS-25","energy":25}'
   Invoke-RestMethod -Uri http://localhost:8082/api/billing/records/SESS-25
   docker compose -f demo/chargesphere/docker-compose.yml logs billing-service
   ```
3. Tear down Compose (`docker compose -f demo/chargesphere/docker-compose.yml down`), mark `S02` as `[x]` in `docs/PROGRESS.md`, update `docs/HANDOFF.md`, commit `[S02]`, and push.

## How to Run (Current State — S02 WIP)
- Run ChargeSphere unit and `@EmbeddedKafka` integration tests (from `demo/chargesphere/`):
  ```powershell
  .\mvnw.cmd clean test package
  ```
- Validate ChargeSphere Compose YAML:
  ```powershell
  docker compose -f demo/chargesphere/docker-compose.yml config --quiet
  ```

## Environment Variables Needed
See [`.env.example`](../.env.example). ChargeSphere defaults (`KAFKA_BOOTSTRAP_SERVERS=localhost:9092`, `chargesphere.billing.tariff-per-kwh=0.30`, `chargesphere.billing.currency=USD`) work out of the box without a `.env` file.

## Known Issues / Host Toolchain Notes
- **Blocker for live Docker Compose E2E check:** Docker Desktop daemon (`npipe:////./pipe/dockerDesktopLinuxEngine`) was stopped during this session; background GUI processes started from subshell commands terminate when the command exits. Please launch **Docker Desktop** directly on Windows before running `docker compose up`.
- `mvn` is not on global PATH, so `demo/chargesphere/` includes the Maven Wrapper (`mvnw` / `mvnw.cmd`).
- `python` (`3.11+`) is not yet installed on PATH (needed starting `S04`).

## Last Passing Check Command
- `.\mvnw.cmd clean test package` in `demo/chargesphere/` (exit code `0`: `charging-service` `5/5` tests passed, `billing-service` `3/3` tests passed including `@EmbeddedKafka` JSON event consumption on `energy.consumed`, executable JARs built).
- `docker compose -f demo/chargesphere/docker-compose.yml config --quiet` (exit code `0`).
