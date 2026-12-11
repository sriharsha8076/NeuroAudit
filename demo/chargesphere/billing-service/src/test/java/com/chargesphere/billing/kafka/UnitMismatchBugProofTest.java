package com.chargesphere.billing.kafka;

import static org.assertj.core.api.Assertions.assertThat;
import static org.junit.jupiter.api.Assertions.assertDoesNotThrow;

import com.chargesphere.billing.model.BillingRecord;
import com.chargesphere.billing.service.BillingService;
import java.math.BigDecimal;
import java.time.Duration;
import java.util.Map;
import java.util.Optional;
import org.apache.kafka.clients.producer.ProducerConfig;
import org.apache.kafka.common.serialization.StringSerializer;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.kafka.core.DefaultKafkaProducerFactory;
import org.springframework.kafka.core.KafkaTemplate;
import org.springframework.kafka.test.EmbeddedKafkaBroker;
import org.springframework.kafka.test.context.EmbeddedKafka;
import org.springframework.kafka.test.utils.KafkaTestUtils;
import org.springframework.test.annotation.DirtiesContext;

/**
 * Proves the silent Wh/kWh semantic bug on branch {@code bug/unit-mismatch}:
 * when charging-service emits 25000 Wh, billing-service throws no exception
 * and bills 25000 * 0.30 = 7500.00 USD instead of 7.50 USD.
 */
@SpringBootTest(properties = {
        "spring.kafka.bootstrap-servers=${spring.embedded.kafka.brokers}",
        "spring.kafka.consumer.auto-offset-reset=earliest",
        "chargesphere.billing.tariff-per-kwh=0.30",
        "chargesphere.billing.currency=USD"
})
@EmbeddedKafka(partitions = 1, topics = "energy.consumed")
@DirtiesContext
class UnitMismatchBugProofTest {

    @Autowired
    private EmbeddedKafkaBroker embeddedKafkaBroker;

    @Autowired
    private BillingService billingService;

    @Test
    void silentWhUnitMismatchProduces1000xOverchargeWithoutException() {
        Map<String, Object> producerProps = KafkaTestUtils.producerProps(embeddedKafkaBroker);
        producerProps.put(ProducerConfig.KEY_SERIALIZER_CLASS_CONFIG, StringSerializer.class);
        producerProps.put(ProducerConfig.VALUE_SERIALIZER_CLASS_CONFIG, StringSerializer.class);

        DefaultKafkaProducerFactory<String, String> factory =
                new DefaultKafkaProducerFactory<>(producerProps);
        KafkaTemplate<String, String> template = new KafkaTemplate<>(factory);

        String whPayload = """
                {
                  "stationId": "ST-01",
                  "sessionId": "SESS-BUG-WH-25",
                  "energy": 25000,
                  "unit": "Wh",
                  "timestamp": "2026-12-11T10:00:00Z"
                }
                """;

        assertDoesNotThrow(() -> template.send("energy.consumed", "SESS-BUG-WH-25", whPayload).get());
        factory.destroy();

        Optional<BillingRecord> record = awaitBillingRecord("SESS-BUG-WH-25", Duration.ofSeconds(10));
        assertThat(record).isPresent();
        assertThat(record.get().reportedUnit()).isEqualTo("Wh");
        assertThat(record.get().energyKwh()).isEqualByComparingTo("25000");

        // Correct bill for 25 kWh (25000 Wh) at 0.30 USD/kWh would be 7.50 USD.
        BigDecimal expectedCorrectBill = new BigDecimal("7.50");
        assertThat(record.get().totalCost()).isNotEqualByComparingTo(expectedCorrectBill);
        assertThat(record.get().totalCost()).isEqualByComparingTo("7500.00");
    }

    private Optional<BillingRecord> awaitBillingRecord(String sessionId, Duration timeout) {
        long deadline = System.nanoTime() + timeout.toNanos();
        while (System.nanoTime() < deadline) {
            Optional<BillingRecord> found = billingService.getRecordBySessionId(sessionId);
            if (found.isPresent()) {
                return found;
            }
            try {
                Thread.sleep(100);
            } catch (InterruptedException ex) {
                Thread.currentThread().interrupt();
                break;
            }
        }
        return billingService.getRecordBySessionId(sessionId);
    }
}
