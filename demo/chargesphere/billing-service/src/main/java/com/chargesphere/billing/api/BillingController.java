package com.chargesphere.billing.api;

import com.chargesphere.billing.model.BillingRecord;
import com.chargesphere.billing.service.BillingService;
import java.util.List;
import java.util.Map;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/**
 * REST endpoints to inspect computed billing records and service configuration.
 */
@RestController
@RequestMapping("/api/billing")
public class BillingController {

    private final BillingService billingService;

    public BillingController(BillingService billingService) {
        this.billingService = billingService;
    }

    @GetMapping("/records")
    public List<BillingRecord> listRecords() {
        return billingService.getRecords();
    }

    @GetMapping("/records/{sessionId}")
    public ResponseEntity<BillingRecord> getRecord(@PathVariable String sessionId) {
        return billingService.getRecordBySessionId(sessionId)
                .map(ResponseEntity::ok)
                .orElseGet(() -> ResponseEntity.notFound().build());
    }

    @GetMapping("/health")
    public Map<String, Object> health() {
        return Map.of(
                "service", "billing-service",
                "status", "UP",
                "expectedUnit", BillingService.EXPECTED_ENERGY_UNIT,
                "tariffPerKwh", billingService.getTariffPerKwh(),
                "currency", billingService.getCurrency()
        );
    }
}
