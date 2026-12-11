package com.chargesphere.charging.api;

import com.chargesphere.charging.event.EnergyConsumedEvent;
import com.chargesphere.charging.kafka.ChargingEventProducer;
import jakarta.validation.Valid;
import java.util.Map;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/**
 * REST endpoints for triggering EV charging session energy events.
 */
@RestController
@RequestMapping("/api/charging")
public class ChargingController {

    private final ChargingEventProducer chargingEventProducer;

    public ChargingController(ChargingEventProducer chargingEventProducer) {
        this.chargingEventProducer = chargingEventProducer;
    }

    @PostMapping("/sessions")
    public ResponseEntity<EnergyConsumedEvent> recordSession(
            @Valid @RequestBody ChargingSessionRequest request
    ) {
        EnergyConsumedEvent event = chargingEventProducer.publishEnergyConsumed(
                request.getStationId(),
                request.getSessionId(),
                request.getEnergy()
        );
        return ResponseEntity.accepted().body(event);
    }

    @GetMapping("/health")
    public Map<String, Object> health() {
        return Map.of(
                "service", "charging-service",
                "status", "UP",
                "unit", ChargingEventProducer.ENERGY_UNIT_KWH
        );
    }
}
