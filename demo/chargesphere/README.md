# ChargeSphere Demo Application

EV charging demo microservices for **NeuroAudit** (`Java 17`, `Spring Boot 3.3.4`, `Apache Kafka`).

## Services

- **charging-service** (`:8081`): Exposes `POST /api/charging/sessions` and publishes `EnergyConsumedEvent` messages (`stationId`, `sessionId`, `energy`, `unit`, `timestamp`) to Kafka topic `energy.consumed`.
- **billing-service** (`:8082`): Listens to `energy.consumed`, computes `cost = kWh x tariff` (default `0.30 USD/kWh`), logs the billed amount, and exposes `GET /api/billing/records`.

## Run Unit & Integration Tests

From `demo/chargesphere`:

```powershell
.\mvnw.cmd test
```

## Run with Docker Compose

From `demo/chargesphere`:

```powershell
docker compose up --build -d
```

Send a `25 kWh` charging session event:

```powershell
Invoke-RestMethod -Method Post -Uri http://localhost:8081/api/charging/sessions `
  -ContentType "application/json" `
  -Body '{"stationId":"ST-01","sessionId":"SESS-25","energy":25}'
```

Inspect computed billing record (`25 * 0.30 = 7.50 USD`):

```powershell
Invoke-RestMethod -Uri http://localhost:8082/api/billing/records/SESS-25
```

## Bug Branch (`bug/unit-mismatch`)

Branch `bug/unit-mismatch` contains the silent `Wh`/`kWh` semantic mismatch target for **NeuroAudit**:
- `charging-service` emits `energy = 25000` with `unit = "Wh"` for a `25` kWh session.
- `billing-service` treats `energy` as `kWh`, throwing no exception and billing `7500.00 USD` (`1000x` overcharge).
- Verified via `UnitMismatchBugProofTest` (`@EmbeddedKafka`) and live Docker Compose on `bug/unit-mismatch`.
