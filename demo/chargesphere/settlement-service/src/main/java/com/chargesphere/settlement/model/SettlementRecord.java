package com.chargesphere.settlement.model;

import java.math.BigDecimal;
import java.time.Instant;

/** Persisted settlement ledger record stored in paise and UTC. */
public record SettlementRecord(
        String settlementId,
        String paymentId,
        String sessionId,
        String stationId,
        BigDecimal amountPaise,
        BigDecimal refundedPaise,
        String currencyUnit,
        PaymentStatus status,
        int lastSequenceNumber,
        Instant settledAtUtc
) {
    public SettlementRecord withRefund(BigDecimal nextRefundedPaise, PaymentStatus nextStatus, int seq) {
        return new SettlementRecord(
                settlementId,
                paymentId,
                sessionId,
                stationId,
                amountPaise,
                nextRefundedPaise,
                currencyUnit,
                nextStatus,
                seq,
                settledAtUtc);
    }
}
