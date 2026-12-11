package com.chargesphere.settlement.event;

import java.math.BigDecimal;

/** Emitted after settlement ledger transitions from CAPTURED to SETTLED. */
public class SettlementCompletedEvent {

    private String settlementId;
    private String paymentId;
    private String sessionId;
    private BigDecimal amountPaise;
    private String status;
    private String settledAtUtc;

    public SettlementCompletedEvent() {}

    public SettlementCompletedEvent(
            String settlementId,
            String paymentId,
            String sessionId,
            BigDecimal amountPaise,
            String status,
            String settledAtUtc) {
        this.settlementId = settlementId;
        this.paymentId = paymentId;
        this.sessionId = sessionId;
        this.amountPaise = amountPaise;
        this.status = status;
        this.settledAtUtc = settledAtUtc;
    }

    public String getSettlementId() {
        return settlementId;
    }

    public void setSettlementId(String settlementId) {
        this.settlementId = settlementId;
    }

    public String getPaymentId() {
        return paymentId;
    }

    public void setPaymentId(String paymentId) {
        this.paymentId = paymentId;
    }

    public String getSessionId() {
        return sessionId;
    }

    public void setSessionId(String sessionId) {
        this.sessionId = sessionId;
    }

    public BigDecimal getAmountPaise() {
        return amountPaise;
    }

    public void setAmountPaise(BigDecimal amountPaise) {
        this.amountPaise = amountPaise;
    }

    public String getStatus() {
        return status;
    }

    public void setStatus(String status) {
        this.status = status;
    }

    public String getSettledAtUtc() {
        return settledAtUtc;
    }

    public void setSettledAtUtc(String settledAtUtc) {
        this.settledAtUtc = settledAtUtc;
    }
}
