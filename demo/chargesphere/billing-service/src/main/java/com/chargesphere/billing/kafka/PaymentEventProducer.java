package com.chargesphere.billing.kafka;

import com.chargesphere.billing.event.PaymentCapturedEvent;
import com.chargesphere.billing.event.PaymentRefundRequestedEvent;
import com.chargesphere.billing.model.BillingRecord;
import java.math.BigDecimal;
import java.time.Clock;
import java.time.Instant;
import java.time.ZoneId;
import java.time.ZoneOffset;
import java.time.format.DateTimeFormatter;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.kafka.core.KafkaTemplate;
import org.springframework.stereotype.Service;

/**
 * Publishes payment capture and refund request events from billing-service to settlement-service.
 */
@Service
public class PaymentEventProducer {

    public static final String CURRENCY_UNIT_PAISE = "paise";
    public static final String EXPECTED_TIMEZONE = "IST";
    private static final BigDecimal PAISE_PER_RUPEE = new BigDecimal("100");

    private final KafkaTemplate<String, PaymentCapturedEvent> paymentCapturedTemplate;
    private final KafkaTemplate<String, PaymentRefundRequestedEvent> paymentRefundTemplate;
    private final String paymentCapturedTopic;
    private final String paymentRefundTopic;
    private final Clock clock;

    @Autowired
    public PaymentEventProducer(
            KafkaTemplate<String, PaymentCapturedEvent> paymentCapturedTemplate,
            KafkaTemplate<String, PaymentRefundRequestedEvent> paymentRefundTemplate,
            @Value("${chargesphere.kafka.topics.payment-captured:payment.captured}") String paymentCapturedTopic,
            @Value("${chargesphere.kafka.topics.payment-refund-requested:payment.refund.requested}") String paymentRefundTopic) {
        this(
                paymentCapturedTemplate,
                paymentRefundTemplate,
                paymentCapturedTopic,
                paymentRefundTopic,
                Clock.systemUTC());
    }

    PaymentEventProducer(
            KafkaTemplate<String, PaymentCapturedEvent> paymentCapturedTemplate,
            KafkaTemplate<String, PaymentRefundRequestedEvent> paymentRefundTemplate,
            String paymentCapturedTopic,
            String paymentRefundTopic,
            Clock clock) {
        this.paymentCapturedTemplate = paymentCapturedTemplate;
        this.paymentRefundTemplate = paymentRefundTemplate;
        this.paymentCapturedTopic = paymentCapturedTopic;
        this.paymentRefundTopic = paymentRefundTopic;
        this.clock = clock;
    }

    public PaymentCapturedEvent publishPaymentCaptured(BillingRecord record, String paymentId) {
        BigDecimal amountPaise = record.totalCost().multiply(PAISE_PER_RUPEE);
        String capturedAtIst =
                DateTimeFormatter.ISO_LOCAL_DATE_TIME.format(Instant.now(clock).atZone(ZoneId.of("Asia/Kolkata")));
        String eventId = "evt-cap-" + paymentId;

        PaymentCapturedEvent event = new PaymentCapturedEvent(
                eventId,
                paymentId,
                record.sessionId(),
                record.stationId(),
                amountPaise,
                CURRENCY_UNIT_PAISE,
                "CAPTURED",
                1,
                capturedAtIst,
                EXPECTED_TIMEZONE);

        paymentCapturedTemplate.send(paymentCapturedTopic, record.sessionId(), event);
        return event;
    }

    public PaymentRefundRequestedEvent publishRefundRequested(
            String paymentId, String sessionId, String refundId, BigDecimal refundAmountPaise) {
        String requestedAtUtc = DateTimeFormatter.ISO_INSTANT.format(Instant.now(clock).atOffset(ZoneOffset.UTC));
        String eventId = "evt-ref-" + refundId;

        PaymentRefundRequestedEvent event = new PaymentRefundRequestedEvent(
                eventId,
                refundId,
                paymentId,
                sessionId,
                refundAmountPaise,
                CURRENCY_UNIT_PAISE,
                "REFUND_REQUESTED",
                2,
                requestedAtUtc,
                EXPECTED_TIMEZONE);

        paymentRefundTemplate.send(paymentRefundTopic, sessionId, event);
        return event;
    }
}
