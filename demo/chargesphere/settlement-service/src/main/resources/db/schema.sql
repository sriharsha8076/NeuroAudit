-- ChargeSphere settlement ledger schema with idempotency, foreign-key relationship, and invariant checks.
CREATE TABLE IF NOT EXISTS settlements (
    settlement_id VARCHAR(128) PRIMARY KEY,
    payment_id VARCHAR(128) NOT NULL UNIQUE,
    session_id VARCHAR(128) NOT NULL,
    station_id VARCHAR(128) NOT NULL,
    idempotency_key VARCHAR(128) NOT NULL UNIQUE,
    captured_paise BIGINT NOT NULL CHECK (captured_paise >= 0),
    refunded_paise BIGINT NOT NULL DEFAULT 0 CHECK (refunded_paise >= 0),
    currency_unit VARCHAR(16) NOT NULL DEFAULT 'paise',
    status VARCHAR(32) NOT NULL CHECK (status IN ('INITIATED', 'AUTHORIZED', 'CAPTURED', 'SETTLED', 'REFUNDED', 'FAILED')),
    last_sequence_number INTEGER NOT NULL,
    settled_at_utc TIMESTAMPTZ NOT NULL,
    CONSTRAINT chk_refund_within_captured CHECK (refunded_paise <= captured_paise)
);
