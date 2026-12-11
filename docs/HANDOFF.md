# NeuroAudit Handoff State

## Current State
- **Completed Steps:**
  - `S01` (`7c69a27`) — Monorepo scaffold, tracking documents, root configuration.
  - `S02` (`be4ae99` + `[S02]` commit) — `demo/chargesphere/` (`charging-service`, `billing-service`, Kafka `energy.consumed` flow, `cost = kWh x tariff`, unit & `@EmbeddedKafka` tests, Docker Compose E2E verified for `25 kWh` -> `7.50 USD`).
- **Current Phase:** Phase 1 (MVP)
- **Active Branch:** `main`
- **Remote:** `origin` -> `https://github.com/sriharsha8076/NeuroAudit.git`

## Exact Next Action
Execute **Step S03**:
- Inject bug on branch/flag `bug/unit-mismatch`:
  - `charging-service` emits Wh (e.g., `25000`, `unit="Wh"`), while `billing-service` still treats the number as `kWh` (no conversion, no exception).
- **Acceptance check:** End-to-end flow shows a wrong bill (`25000 * 0.30 = 7500.00 USD` instead of `7.50 USD`) with no exception; keep an automated test proving it.

## How to Run (Current State — S02 Done)
- Run ChargeSphere unit & `@EmbeddedKafka` integration tests (from `demo/chargesphere/`):
  ```powershell
  .\mvnw.cmd clean test package
  ```
- Run live Docker Compose stack (`kafka` + `charging-service` + `billing-service`):
  ```powershell
  docker compose -f demo/chargesphere/docker-compose.yml up --build -d --wait
  Invoke-RestMethod -Method Post -Uri http://localhost:8081/api/charging/sessions -ContentType 'application/json' -Body '{"stationId":"ST-01","sessionId":"SESS-25","energy":25}'
  Invoke-RestMethod -Uri http://localhost:8082/api/billing/records/SESS-25
  docker compose -f demo/chargesphere/docker-compose.yml logs billing-service
  docker compose -f demo/chargesphere/docker-compose.yml down
  ```

## Environment Variables Needed
See [`.env.example`](../.env.example). ChargeSphere defaults (`KAFKA_BOOTSTRAP_SERVERS=localhost:9092`, `chargesphere.billing.tariff-per-kwh=0.30`, `chargesphere.billing.currency=USD`) work out of the box without a `.env` file.

## Known Issues / Host Toolchain Notes
- If Docker Desktop is not already running on Windows before invoking `docker compose` from a subshell, run `docker desktop start` in the **same** PowerShell command session before `docker compose ...` (because child GUI processes started from a subshell exit when the command ends).
- `mvn` is not on global PATH; use `demo/chargesphere/mvnw.cmd` (`./mvnw` on Linux/macOS).
- `python` (`3.11+`) is not yet installed on PATH (needed starting `S04`).

## Last Passing Check Command
- `.\mvnw.cmd clean test package` in `demo/chargesphere/` (`charging-service` `5/5`, `billing-service` `3/3`, `BUILD SUCCESS`).
- Live Docker Compose E2E (`docker compose -f demo/chargesphere/docker-compose.yml up --build -d --wait`): `POST /api/charging/sessions` (`energy: 25`) -> Kafka `energy.consumed` -> `billing-service` logged `Computed billing amount sessionId=SESS-25 stationId=ST-01 energy=25 kWh (eventUnit=kWh) tariff=0.3 cost=7.50 USD` and `GET /api/billing/records/SESS-25` returned `totalCost: 7.50`.
