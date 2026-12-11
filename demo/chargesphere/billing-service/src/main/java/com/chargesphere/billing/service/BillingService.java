package com.chargesphere.billing.service;

import com.chargesphere.billing.event.EnergyConsumedEvent;
import com.chargesphere.billing.model.BillingRecord;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.Clock;
import java.time.Instant;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

/**
 * Computes charging session cost using {@code cost = kWh * tariff}.
 */
@Service
public class BillingService {

    private static final Logger log = LoggerFactory.getLogger(BillingService.class);

    public static final String EXPECTED_ENERGY_UNIT = "kWh";

    private final BigDecimal tariffPerKwh;
    private final String currency;
    private final Clock clock;
    private final Map<String, BillingRecord> records =
            Collections.synchronizedMap(new LinkedHashMap<>());

    @Autowired
    public BillingService(
            @Value("${chargesphere.billing.tariff-per-kwh:0.30}") BigDecimal tariffPerKwh,
            @Value("${chargesphere.billing.currency:USD}") String currency
    ) {
        this(tariffPerKwh, currency, Clock.systemUTC());
    }

    BillingService(BigDecimal tariffPerKwh, String currency, Clock clock) {
        this.tariffPerKwh = tariffPerKwh;
        this.currency = currency;
        this.clock = clock;
    }

    /**
     * Computes {@code cost = energyKwh * tariffPerKwh}, rounded to 2 decimal places.
     */
    public BigDecimal computeCost(BigDecimal energyKwh) {
        if (energyKwh == null || energyKwh.compareTo(BigDecimal.ZERO) < 0) {
            throw new IllegalArgumentException("energy must be non-negative");
        }
        return energyKwh.multiply(tariffPerKwh).setScale(2, RoundingMode.HALF_UP);
    }

    /**
     * Bills an {@link EnergyConsumedEvent} by interpreting {@code event.getEnergy()} as kWh.
     */
    public BillingRecord processEnergyConsumed(EnergyConsumedEvent event) {
        if (event == null) {
            throw new IllegalArgumentException("event must not be null");
        }
        if (event.getSessionId() == null || event.getSessionId().isBlank()) {
            throw new IllegalArgumentException("sessionId must not be blank");
        }

        // Billing assumes incoming event energy is measured in kWh.
        BigDecimal energyKwh = event.getEnergy();
        BigDecimal totalCost = computeCost(energyKwh);

        BillingRecord record = new BillingRecord(
                event.getSessionId(),
                event.getStationId(),
                energyKwh,
                event.getUnit(),
                tariffPerKwh,
                totalCost,
                currency,
                Instant.now(clock)
        );
        records.put(event.getSessionId(), record);

        log.info(
                "Computed billing amount sessionId={} stationId={} energy={} kWh (eventUnit={}) tariff={} cost={} {}",
                record.sessionId(),
                record.stationId(),
                record.energyKwh(),
                record.reportedUnit(),
                record.tariffPerKwh(),
                record.totalCost(),
                record.currency()
        );
        return record;
    }

    public List<BillingRecord> getRecords() {
        synchronized (records) {
            return new ArrayList<>(records.values());
        }
    }

    public Optional<BillingRecord> getRecordBySessionId(String sessionId) {
        return Optional.ofNullable(records.get(sessionId));
    }

    public BigDecimal getTariffPerKwh() {
        return tariffPerKwh;
    }

    public String getCurrency() {
        return currency;
    }
}
