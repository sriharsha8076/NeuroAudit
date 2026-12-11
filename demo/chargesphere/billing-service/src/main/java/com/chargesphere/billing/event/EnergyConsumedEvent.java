package com.chargesphere.billing.event;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.Objects;

/**
 * Consumer-side representation of the {@code energy.consumed} Kafka event.
 * Billing expects {@code energy} in kilowatt-hours (kWh).
 */
public class EnergyConsumedEvent {

    private String stationId;
    private String sessionId;
    /** Energy consumed during the charging session, expected in kWh. */
    private BigDecimal energy;
    private String unit;
    private Instant timestamp;

    public EnergyConsumedEvent() {
    }

    public EnergyConsumedEvent(
            String stationId,
            String sessionId,
            BigDecimal energy,
            String unit,
            Instant timestamp
    ) {
        this.stationId = stationId;
        this.sessionId = sessionId;
        this.energy = energy;
        this.unit = unit;
        this.timestamp = timestamp;
    }

    public String getStationId() {
        return stationId;
    }

    public void setStationId(String stationId) {
        this.stationId = stationId;
    }

    public String getSessionId() {
        return sessionId;
    }

    public void setSessionId(String sessionId) {
        this.sessionId = sessionId;
    }

    public BigDecimal getEnergy() {
        return energy;
    }

    public void setEnergy(BigDecimal energy) {
        this.energy = energy;
    }

    public String getUnit() {
        return unit;
    }

    public void setUnit(String unit) {
        this.unit = unit;
    }

    public Instant getTimestamp() {
        return timestamp;
    }

    public void setTimestamp(Instant timestamp) {
        this.timestamp = timestamp;
    }

    @Override
    public boolean equals(Object o) {
        if (this == o) return true;
        if (!(o instanceof EnergyConsumedEvent that)) return false;
        return Objects.equals(stationId, that.stationId)
                && Objects.equals(sessionId, that.sessionId)
                && Objects.equals(energy, that.energy)
                && Objects.equals(unit, that.unit)
                && Objects.equals(timestamp, that.timestamp);
    }

    @Override
    public int hashCode() {
        return Objects.hash(stationId, sessionId, energy, unit, timestamp);
    }

    @Override
    public String toString() {
        return "EnergyConsumedEvent{"
                + "stationId='" + stationId + '\''
                + ", sessionId='" + sessionId + '\''
                + ", energy=" + energy
                + ", unit='" + unit + '\''
                + ", timestamp=" + timestamp
                + '}';
    }
}
