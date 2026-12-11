package com.chargesphere.billing.event;

import java.math.BigDecimal;

/** Refund request event emitted by billing-service after a payment capture event. */
public class PaymentRefundRequestedEvent {

    private String eventId;
    private String refundId;
    private String paymentId;
    private String sessionId;
    private BigDecimal refundAmount;
    private String currencyUnit;
    private String status;
    private int sequenceNumber;
    private String requestedAt;
    private String timezone;

    public PaymentRefundRequestedEvent() {}

    public PaymentRefundRequestedEvent(
            String eventId,
            String refundId,
            String paymentId,
            String sessionId,
            BigDecimal refundAmount,
            String currencyUnit,
            String status,
            int sequenceNumber,
            String requestedAt,
            String timezone) {
        this.eventId = eventId;
        this.refundId = refundId;
        this.paymentId = paymentId;
        this.sessionId = sessionId;
        this.refundAmount = refundAmount;
        this.currencyUnit = currencyUnit;
        this.status = status;
        this.sequenceNumber = sequenceNumber;
        this.requestedAt = requestedAt;
        this.timezone = timezone;
    }

    public String getEventId() {
        return eventId;
    }

    public void setEventId(String eventId) {
        this.eventId = eventId;
    }

    public String getRefundId() {
        return refundId;
    }

    public void setRefundId(String refundId) {
        this.refundId = refundId;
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

    public BigDecimal getRefundAmount() {
        return refundAmount;
    }

    public void setRefundAmount(BigDecimal refundAmount) {
        this.refundAmount = refundAmount;
    }

    public String getCurrencyUnit() {
        return currencyUnit;
    }

    public void setCurrencyUnit(String currencyUnit) {
        this.currencyUnit = currencyUnit;
    }

    public String getStatus() {
        return status;
    }

    public void setStatus(String status) {
        this.status = status;
    }

    public int getSequenceNumber() {
        return sequenceNumber;
    }

    public void setSequenceNumber(int sequenceNumber) {
        this.sequenceNumber = sequenceNumber;
    }

    public String getRequestedAt() {
        return requestedAt;
    }

    public void setRequestedAt(String requestedAt) {
        this.requestedAt = requestedAt;
    }

    public String getTimezone() {
        return timezone;
    }

    public void setTimezone(String timezone) {
        this.timezone = timezone;
    }
}
