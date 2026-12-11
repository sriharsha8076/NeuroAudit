# ChargeSphere Domain Rules & Cross-Service Semantic Contracts

- **ENERGY_UNIT**: `charging-service` emits `EnergyConsumedEvent.energy` in `kWh`; `billing-service` interprets `energy` in `kWh`.
- **CURRENCY_UNIT**: `billing-service` emits `PaymentCapturedEvent.amount` and `PaymentRefundRequestedEvent.refundAmount` in `paise`; `settlement-service` expects `paise` (100 paise = 1 INR rupee).
- **TIMEZONE**: All event timestamps (`EnergyConsumedEvent.timestamp`, `PaymentCapturedEvent.capturedAt`, `PaymentRefundRequestedEvent.requestedAt`) must be emitted and interpreted in `UTC` (`ZoneOffset.UTC`).
- **STATE_MACHINE** (`PaymentStatus`): `INITIATED -> AUTHORIZED -> CAPTURED -> SETTLED -> REFUNDED` (`INITIATED -> FAILED`, `AUTHORIZED -> FAILED`; `REFUNDED` and `FAILED` are terminal states).
- **EVENT_ORDERING**: `energy.consumed` -> `payment.captured` (sequence 1) -> `settlement.completed` -> `payment.refund.requested` (sequence 2).
- **IDEMPOTENCY**: All Kafka payment and settlement consumers (`settlement-service`) must deduplicate events by `eventId` before mutating ledger state.
- **RELATIONSHIP**: `PaymentCapturedEvent.sessionId` and `SettlementRecord.sessionId` must reference `EnergyConsumedEvent.sessionId`, never `stationId` or `paymentId`.
- **INVARIANT**: `refund <= captured` (`refundedPaise + refundAmount <= capturedPaise` on all refund operations).
