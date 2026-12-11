package com.chargesphere.charging.kafka;

import com.chargesphere.charging.event.EnergyConsumedEvent;
import java.math.BigDecimal;
import java.time.Clock;
import java.time.Instant;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.kafka.core.KafkaTemplate;
import org.springframework.stereotype.Service;

/**
 * Publishes energy consumption events to the {@code energy.consumed} Kafka topic.
 */
@Service
public class ChargingEventProducer {

    private static final Logger log = LoggerFactory.getLogger(ChargingEventProducer.class);

    public static final String ENERGY_UNIT_WH = "Wh";
    private static final BigDecimal WH_PER_KWH = new BigDecimal("1000");

    private final KafkaTemplate<String, EnergyConsumedEvent> kafkaTemplate;
    private final String topic;
    private final Clock clock;

    @Autowired
    public ChargingEventProducer(
            KafkaTemplate<String, EnergyConsumedEvent> kafkaTemplate,
            @Value("${chargesphere.kafka.topics.energy-consumed:energy.consumed}") String topic
    ) {
        this(kafkaTemplate, topic, Clock.systemUTC());
    }

    ChargingEventProducer(
            KafkaTemplate<String, EnergyConsumedEvent> kafkaTemplate,
            String topic,
            Clock clock
    ) {
        this.kafkaTemplate = kafkaTemplate;
        this.topic = topic;
        this.clock = clock;
    }

    public EnergyConsumedEvent publishEnergyConsumed(
            String stationId,
            String sessionId,
            BigDecimal energy
    ) {
        if (stationId == null || stationId.isBlank()) {
            throw new IllegalArgumentException("stationId must not be blank");
        }
        if (sessionId == null || sessionId.isBlank()) {
            throw new IllegalArgumentException("sessionId must not be blank");
        }
        if (energy == null || energy.compareTo(BigDecimal.ZERO) < 0) {
            throw new IllegalArgumentException("energy must be non-negative");
        }

        // Convert incoming kWh session reading to Wh for telemetry emission.
        BigDecimal energyWh = energy.multiply(WH_PER_KWH);
        EnergyConsumedEvent event = new EnergyConsumedEvent(
                stationId,
                sessionId,
                energyWh,
                ENERGY_UNIT_WH,
                Instant.now(clock)
        );

        kafkaTemplate.send(topic, sessionId, event);
        log.info(
                "Published energy event topic={} stationId={} sessionId={} energy={} unit={}",
                topic,
                event.getStationId(),
                event.getSessionId(),
                event.getEnergy(),
                event.getUnit()
        );
        return event;
    }
}
