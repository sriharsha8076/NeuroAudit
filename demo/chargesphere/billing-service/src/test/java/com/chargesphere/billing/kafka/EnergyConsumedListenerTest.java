package com.chargesphere.billing.kafka;

import static org.assertj.core.api.Assertions.assertThat;

import com.chargesphere.billing.model.BillingRecord;
import com.chargesphere.billing.service.BillingService;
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

@SpringBootTest(properties = {
        "spring.kafka.bootstrap-servers=${spring.embedded.kafka.brokers}",
        "spring.kafka.consumer.auto-offset-reset=earliest",
        "chargesphere.billing.tariff-per-kwh=0.30",
        "chargesphere.billing.currency=USD"
})
@EmbeddedKafka(partitions = 1, topics = "energy.consumed")
@DirtiesContext
class EnergyConsumedListenerTest {

    @Autowired
    private EmbeddedKafkaBroker embeddedKafkaBroker;

    @Autowired
    private BillingService billingService;

    @Test
    void consumesEnergyConsumedJsonEventAndStoresCorrectBillingRecord() throws Exception {
        Map<String, Object> producerProps = KafkaTestUtils.producerProps(embeddedKafkaBroker);
        producerProps.put(ProducerConfig.KEY_SERIALIZER_CLASS_CONFIG, StringSerializer.class);
        producerProps.put(ProducerConfig.VALUE_SERIALIZER_CLASS_CONFIG, StringSerializer.class);

        DefaultKafkaProducerFactory<String, String> factory =
                new DefaultKafkaProducerFactory<>(producerProps);
        KafkaTemplate<String, String> template = new KafkaTemplate<>(factory);

        String payload = """
                {
                  "stationId": "ST-01",
                  "sessionId": "SESS-E2E-25",
                  "energy": 25,
                  "unit": "kWh",
                  "timestamp": "2026-12-11T10:00:00Z"
                }
                """;
        template.send("energy.consumed", "SESS-E2E-25", payload).get();
        factory.destroy();

        Optional<BillingRecord> record = awaitBillingRecord("SESS-E2E-25", Duration.ofSeconds(10));
        assertThat(record).isPresent();
        assertThat(record.get().energyKwh()).isEqualByComparingTo("25");
        assertThat(record.get().reportedUnit()).isEqualTo("kWh");
        assertThat(record.get().totalCost()).isEqualByComparingTo("7.50");
        assertThat(record.get().currency()).isEqualTo("USD");
    }

    private Optional<BillingRecord> awaitBillingRecord(String sessionId, Duration timeout)
            throws InterruptedException {
        long deadline = System.nanoTime() + timeout.toNanos();
        while (System.nanoTime() < deadline) {
            Optional<BillingRecord> found = billingService.getRecordBySessionId(sessionId);
            if (found.isPresent()) {
                return found;
            }
            Thread.sleep(100);
        }
        return billingService.getRecordBySessionId(sessionId);
    }
}
