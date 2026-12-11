package com.chargesphere.charging.kafka;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.Mockito.verify;

import com.chargesphere.charging.event.EnergyConsumedEvent;
import java.math.BigDecimal;
import java.time.Clock;
import java.time.Instant;
import java.time.ZoneOffset;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.ArgumentCaptor;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.kafka.core.KafkaTemplate;

@ExtendWith(MockitoExtension.class)
class ChargingEventProducerTest {

    private static final Instant FIXED_NOW = Instant.parse("2026-12-11T10:00:00Z");

    @Mock
    private KafkaTemplate<String, EnergyConsumedEvent> kafkaTemplate;

    private ChargingEventProducer producer;

    @BeforeEach
    void setUp() {
        producer = new ChargingEventProducer(
                kafkaTemplate,
                "energy.consumed",
                Clock.fixed(FIXED_NOW, ZoneOffset.UTC)
        );
    }

    @Test
    void publishEnergyConsumedEmitsEventInKilowattHours() {
        EnergyConsumedEvent result = producer.publishEnergyConsumed(
                "ST-01",
                "SESS-25",
                new BigDecimal("25")
        );

        ArgumentCaptor<EnergyConsumedEvent> eventCaptor =
                ArgumentCaptor.forClass(EnergyConsumedEvent.class);
        verify(kafkaTemplate).send(
                org.mockito.ArgumentMatchers.eq("energy.consumed"),
                org.mockito.ArgumentMatchers.eq("SESS-25"),
                eventCaptor.capture()
        );

        EnergyConsumedEvent sent = eventCaptor.getValue();
        assertThat(sent).isEqualTo(result);
        assertThat(sent.getStationId()).isEqualTo("ST-01");
        assertThat(sent.getSessionId()).isEqualTo("SESS-25");
        assertThat(sent.getEnergy()).isEqualByComparingTo("25");
        assertThat(sent.getUnit()).isEqualTo("kWh");
        assertThat(sent.getTimestamp()).isEqualTo(FIXED_NOW);
    }

    @Test
    void publishEnergyConsumedRejectsNegativeEnergy() {
        assertThatThrownBy(() ->
                producer.publishEnergyConsumed("ST-01", "SESS-NEG", new BigDecimal("-1")))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessageContaining("non-negative");
    }
}
