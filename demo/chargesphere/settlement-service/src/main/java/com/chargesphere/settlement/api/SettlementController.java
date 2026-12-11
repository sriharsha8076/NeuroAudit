package com.chargesphere.settlement.api;

import com.chargesphere.settlement.model.SettlementRecord;
import com.chargesphere.settlement.service.SettlementService;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/** Exposes settlement lookup endpoints for ChargeSphere verification. */
@RestController
@RequestMapping("/api/settlements")
public class SettlementController {

    private final SettlementService settlementService;

    public SettlementController(SettlementService settlementService) {
        this.settlementService = settlementService;
    }

    @GetMapping("/{paymentId}")
    public ResponseEntity<SettlementRecord> getSettlement(@PathVariable String paymentId) {
        return settlementService
                .findByPaymentId(paymentId)
                .map(ResponseEntity::ok)
                .orElseGet(() -> ResponseEntity.notFound().build());
    }
}
