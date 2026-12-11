package com.chargesphere.billing.event;

import java.math.BigDecimal;

/** Payment capture event emitted by billing-service in paise (INR minor units) and UTC. */
public class PaymentCapturedEvent {

    private String eventId;
    private String paymentId;
    private String sessionId;
    private String stationId;
    private BigDecimal amount;
    private String currencyUnit;
    private String status;
    private int sequenceNumber;
    private String capturedAt;
    private String timezone;

    public PaymentCapturedEvent() {}

    public PaymentCapturedEvent(
            String eventId,
            String paymentId,
            String sessionId,
            String stationId,
            BigDecimal amount,
            String currencyUnit,
            String status,
            int sequenceNumber,
            String capturedAt,
            String timezone) {
        this.eventId = eventId;
        this.paymentId = paymentId;
        this.sessionId = sessionId;
        this.stationId = stationId;
        this.amount = amount;
        this.currencyUnit = currencyUnit;
        this.status = status;
        this.sequenceNumber = sequenceNumber;
        this.capturedAt = capturedAt;
        this.timezone = timezone;
    }

    public String getEventId() {
        return eventId;
    }

    public void setEventId(String eventId) {
        this.eventId = eventId;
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

    public String getStationId() {
        return stationId;
    }

    public void setStationId(String stationId) {
        this.stationId = stationId;
    }

    public BigDecimal getAmount() {
        return amount;
    }

    public void setAmount(BigDecimal amount) {
        this.amount = amount;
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

    public String getCapturedAt() {
        return capturedAt;
    }

    public void setCapturedAt(String capturedAt) {
        this.capturedAt = capturedAt;
    }

    public String getTimezone() {
        return timezone;
    }

    public void setTimezone(String timezone) {
        this.timezone = timezone;
    }
}
