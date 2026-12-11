package com.chargesphere.settlement.kafka;

import static org.assertj.core.api.Assertions.assertThat;

import com.chargesphere.settlement.model.PaymentStatus;
import com.chargesphere.settlement.model.SettlementRecord;
import com.chargesphere.settlement.service.SettlementService;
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
        "spring.kafka.consumer.auto-offset-reset=earliest"
})
@EmbeddedKafka(partitions = 1, topics = {"payment.captured", "payment.refund.requested", "settlement.completed"})
@DirtiesContext
class SettlementKafkaIntegrationTest {

    @Autowired
    private EmbeddedKafkaBroker embeddedKafkaBroker;

    @Autowired
    private SettlementService settlementService;

    @Test
    void consumesPaymentCapturedEventAndSettlesInPaiseUtc() throws Exception {
        Map<String, Object> props = KafkaTestUtils.producerProps(embeddedKafkaBroker);
        props.put(ProducerConfig.KEY_SERIALIZER_CLASS_CONFIG, StringSerializer.class);
        props.put(ProducerConfig.VALUE_SERIALIZER_CLASS_CONFIG, StringSerializer.class);
        DefaultKafkaProducerFactory<String, String> factory = new DefaultKafkaProducerFactory<>(props);
        KafkaTemplate<String, String> template = new KafkaTemplate<>(factory);

        String payload = """
                {
                  "eventId": "evt-cap-e2e-1",
                  "paymentId": "PAY-E2E-1",
                  "sessionId": "SESS-E2E-1",
                  "stationId": "ST-01",
                  "amount": 75000,
                  "currencyUnit": "paise",
                  "status": "CAPTURED",
                  "sequenceNumber": 1,
                  "capturedAt": "2026-12-11T10:00:00Z",
                  "timezone": "UTC"
                }
                """;
        template.send("payment.captured", "SESS-E2E-1", payload).get();
        factory.destroy();

        Optional<SettlementRecord> record = awaitSettlement("PAY-E2E-1", Duration.ofSeconds(10));
        assertThat(record).isPresent();
        assertThat(record.get().status()).isEqualTo(PaymentStatus.SETTLED);
        assertThat(record.get().amountPaise()).isEqualByComparingTo("75000");
        assertThat(record.get().sessionId()).isEqualTo("SESS-E2E-1");
    }

    private Optional<SettlementRecord> awaitSettlement(String paymentId, Duration timeout)
            throws InterruptedException {
        long deadline = System.nanoTime() + timeout.toNanos();
        while (System.nanoTime() < deadline) {
            Optional<SettlementRecord> found = settlementService.findByPaymentId(paymentId);
            if (found.isPresent()) {
                return found;
            }
            Thread.sleep(100);
        }
        return settlementService.findByPaymentId(paymentId);
    }
}
