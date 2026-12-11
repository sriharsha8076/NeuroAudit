package com.chargesphere.charging.api;

import jakarta.validation.constraints.DecimalMin;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import java.math.BigDecimal;

/**
 * HTTP request payload to record an EV charging session and emit a Kafka event.
 */
public class ChargingSessionRequest {

    @NotBlank(message = "stationId is required")
    private String stationId;

    @NotBlank(message = "sessionId is required")
    private String sessionId;

    @NotNull(message = "energy is required")
    @DecimalMin(value = "0.0", inclusive = true, message = "energy must be non-negative")
    private BigDecimal energy;

    public ChargingSessionRequest() {
    }

    public ChargingSessionRequest(String stationId, String sessionId, BigDecimal energy) {
        this.stationId = stationId;
        this.sessionId = sessionId;
        this.energy = energy;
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
}
