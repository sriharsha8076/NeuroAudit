package com.chargesphere.settlement.kafka;

import com.chargesphere.settlement.event.PaymentCapturedEvent;
import com.chargesphere.settlement.event.PaymentRefundRequestedEvent;
import com.chargesphere.settlement.event.SettlementCompletedEvent;
import com.chargesphere.settlement.model.SettlementRecord;
import com.chargesphere.settlement.service.SettlementService;
import java.util.HashMap;
import java.util.Map;
import org.apache.kafka.clients.producer.ProducerConfig;
import org.apache.kafka.common.serialization.StringSerializer;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.kafka.annotation.KafkaListener;
import org.springframework.kafka.core.DefaultKafkaProducerFactory;
import org.springframework.kafka.core.KafkaTemplate;
import org.springframework.kafka.support.serializer.JsonSerializer;
import org.springframework.stereotype.Component;

/** Consumes payment capture/refund events and emits settlement completion events. */
@Component
@Configuration
public class SettlementKafkaListeners {

    private final SettlementService settlementService;
    private final KafkaTemplate<String, SettlementCompletedEvent> settlementTemplate;
    private final String settlementTopic;

    public SettlementKafkaListeners(
            SettlementService settlementService,
            KafkaTemplate<String, SettlementCompletedEvent> settlementTemplate,
            @Value("${chargesphere.kafka.topics.settlement-completed:settlement.completed}") String settlementTopic) {
        this.settlementService = settlementService;
        this.settlementTemplate = settlementTemplate;
        this.settlementTopic = settlementTopic;
    }

    @Bean
    public static KafkaTemplate<String, SettlementCompletedEvent> settlementCompletedKafkaTemplate(
            @Value("${spring.kafka.bootstrap-servers:localhost:9092}") String bootstrapServers) {
        Map<String, Object> props = new HashMap<>();
        props.put(ProducerConfig.BOOTSTRAP_SERVERS_CONFIG, bootstrapServers);
        props.put(ProducerConfig.KEY_SERIALIZER_CLASS_CONFIG, StringSerializer.class);
        props.put(ProducerConfig.VALUE_SERIALIZER_CLASS_CONFIG, JsonSerializer.class);
        props.put(JsonSerializer.ADD_TYPE_INFO_HEADERS, false);
        return new KafkaTemplate<>(new DefaultKafkaProducerFactory<>(props));
    }

    @KafkaListener(
            topics = "${chargesphere.kafka.topics.payment-captured:payment.captured}",
            groupId = "${spring.kafka.consumer.group-id:settlement-service-group}",
            properties = {"spring.json.value.default.type=com.chargesphere.settlement.event.PaymentCapturedEvent"})
    public void onPaymentCaptured(PaymentCapturedEvent event) {
        SettlementRecord settled = settlementService.processPaymentCaptured(event);
        if (settled != null) {
            settlementTemplate.send(
                    settlementTopic,
                    settled.sessionId(),
                    new SettlementCompletedEvent(
                            settled.settlementId(),
                            settled.paymentId(),
                            settled.sessionId(),
                            settled.amountPaise(),
                            settled.status().name(),
                            settled.settledAtUtc().toString()));
        }
    }

    @KafkaListener(
            topics = "${chargesphere.kafka.topics.payment-refund-requested:payment.refund.requested}",
            groupId = "${spring.kafka.consumer.group-id:settlement-service-group}",
            properties = {"spring.json.value.default.type=com.chargesphere.settlement.event.PaymentRefundRequestedEvent"})
    public void onPaymentRefundRequested(PaymentRefundRequestedEvent event) {
        settlementService.processRefundRequested(event);
    }
}
