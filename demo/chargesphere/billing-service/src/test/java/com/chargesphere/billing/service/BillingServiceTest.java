package com.chargesphere.billing.service;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.chargesphere.billing.event.EnergyConsumedEvent;
import com.chargesphere.billing.model.BillingRecord;
import java.math.BigDecimal;
import java.time.Clock;
import java.time.Instant;
import java.time.ZoneOffset;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

class BillingServiceTest {

    private static final Instant FIXED_NOW = Instant.parse("2026-12-11T10:05:00Z");

    private BillingService billingService;

    @BeforeEach
    void setUp() {
        billingService = new BillingService(
                new BigDecimal("0.30"),
                "USD",
                Clock.fixed(FIXED_NOW, ZoneOffset.UTC)
        );
    }

    @Test
    void computesCorrectCostForTwentyFiveKilowattHours() {
        EnergyConsumedEvent event = new EnergyConsumedEvent(
                "ST-01",
                "SESS-25",
                new BigDecimal("25"),
                "kWh",
                Instant.parse("2026-12-11T10:00:00Z")
        );

        BillingRecord record = billingService.processEnergyConsumed(event);

        assertThat(record.sessionId()).isEqualTo("SESS-25");
        assertThat(record.stationId()).isEqualTo("ST-01");
        assertThat(record.energyKwh()).isEqualByComparingTo("25");
        assertThat(record.reportedUnit()).isEqualTo("kWh");
        assertThat(record.tariffPerKwh()).isEqualByComparingTo("0.30");
        assertThat(record.totalCost()).isEqualByComparingTo("7.50");
        assertThat(record.currency()).isEqualTo("USD");
        assertThat(record.billedAt()).isEqualTo(FIXED_NOW);
    }

    @Test
    void rejectsNegativeEnergy() {
        EnergyConsumedEvent event = new EnergyConsumedEvent(
                "ST-01",
                "SESS-BAD",
                new BigDecimal("-5"),
                "kWh",
                Instant.now()
        );

        assertThatThrownBy(() -> billingService.processEnergyConsumed(event))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessageContaining("non-negative");
    }
}
