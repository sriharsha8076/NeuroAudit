package com.chargesphere.billing.model;

import java.math.BigDecimal;
import java.time.Instant;

/**
 * Calculated customer billing record for a charging session.
 */
public record BillingRecord(
        String sessionId,
        String stationId,
        BigDecimal energyKwh,
        String reportedUnit,
        BigDecimal tariffPerKwh,
        BigDecimal totalCost,
        String currency,
        Instant billedAt
) {
}
