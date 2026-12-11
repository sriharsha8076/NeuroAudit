package com.chargesphere.billing.kafka;

import com.chargesphere.billing.event.EnergyConsumedEvent;
import com.chargesphere.billing.service.BillingService;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.kafka.annotation.KafkaListener;
import org.springframework.stereotype.Component;

/**
 * Consumes {@code energy.consumed} events from Kafka and delegates billing computation.
 */
@Component
public class EnergyConsumedListener {

    private static final Logger log = LoggerFactory.getLogger(EnergyConsumedListener.class);

    private final BillingService billingService;

    public EnergyConsumedListener(BillingService billingService) {
        this.billingService = billingService;
    }

    @KafkaListener(
            topics = "${chargesphere.kafka.topics.energy-consumed:energy.consumed}",
            groupId = "${spring.kafka.consumer.group-id:billing-service-group}"
    )
    public void onEnergyConsumed(EnergyConsumedEvent event) {
        log.debug("Received energy.consumed event: {}", event);
        billingService.processEnergyConsumed(event);
    }
}
