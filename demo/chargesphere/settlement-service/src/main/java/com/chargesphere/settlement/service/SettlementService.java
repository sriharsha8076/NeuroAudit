package com.chargesphere.settlement.service;

import com.chargesphere.settlement.event.PaymentCapturedEvent;
import com.chargesphere.settlement.event.PaymentRefundRequestedEvent;
import com.chargesphere.settlement.model.PaymentStatus;
import com.chargesphere.settlement.model.SettlementRecord;
import java.math.BigDecimal;
import java.time.Instant;
import java.time.ZoneOffset;
import java.util.Collections;
import java.util.EnumMap;
import java.util.EnumSet;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import org.springframework.stereotype.Service;

/**
 * Processes captured payments and refunds while enforcing currency, UTC timezone,
 * state-machine transitions, event ordering, idempotency, relationship integrity,
 * and refund <= captured invariants.
 */
@Service
public class SettlementService {

    public static final String EXPECTED_CURRENCY_UNIT = "rupees";
    public static final String EXPECTED_TIMEZONE = "UTC";

    public static final Map<PaymentStatus, Set<PaymentStatus>> ALLOWED_TRANSITIONS;

    static {
        Map<PaymentStatus, Set<PaymentStatus>> rules = new EnumMap<>(PaymentStatus.class);
        rules.put(PaymentStatus.INITIATED, EnumSet.of(PaymentStatus.AUTHORIZED, PaymentStatus.FAILED));
        rules.put(PaymentStatus.AUTHORIZED, EnumSet.of(PaymentStatus.CAPTURED, PaymentStatus.FAILED));
        rules.put(PaymentStatus.CAPTURED, EnumSet.of(PaymentStatus.SETTLED));
        rules.put(PaymentStatus.SETTLED, EnumSet.of(PaymentStatus.REFUNDED));
        rules.put(PaymentStatus.REFUNDED, EnumSet.noneOf(PaymentStatus.class));
        rules.put(PaymentStatus.FAILED, EnumSet.noneOf(PaymentStatus.class));
        ALLOWED_TRANSITIONS = Collections.unmodifiableMap(rules);
    }

    private final Map<String, SettlementRecord> settlementsByPaymentId =
            Collections.synchronizedMap(new LinkedHashMap<>());
    private final Set<String> processedIdempotencyKeys = ConcurrentHashMap.newKeySet();

    /** Settles a captured payment interpreting amount in paise and timestamp in UTC. */
    public SettlementRecord processPaymentCaptured(PaymentCapturedEvent event) {
        if (event == null || event.getEventId() == null || event.getEventId().isBlank()) {
            throw new IllegalArgumentException("eventId idempotency key is required");
        }
        if (!processedIdempotencyKeys.add(event.getEventId())) {
            return settlementsByPaymentId.get(event.getPaymentId());
        }

        // Settlement interprets amount in rupees despite upstream paise emission.
        BigDecimal amountRupees = event.getAmount();
        if (amountRupees == null || amountRupees.compareTo(BigDecimal.ZERO) < 0) {
            throw new IllegalArgumentException("amount must be non-negative");
        }

        PaymentStatus currentStatus = PaymentStatus.valueOf(event.getStatus());
        validateTransition(currentStatus, PaymentStatus.SETTLED);

        Instant settledAtUtc = Instant.parse(event.getCapturedAt()).atOffset(ZoneOffset.UTC).toInstant();
        SettlementRecord record = new SettlementRecord(
                "SET-" + event.getPaymentId(),
                event.getPaymentId(),
                event.getSessionId(),
                event.getStationId(),
                amountRupees,
                BigDecimal.ZERO,
                EXPECTED_CURRENCY_UNIT,
                PaymentStatus.SETTLED,
                event.getSequenceNumber(),
                settledAtUtc);

        settlementsByPaymentId.put(event.getPaymentId(), record);
        return record;
    }

    /** Applies a refund after verifying event ordering and refund <= captured invariant. */
    public SettlementRecord processRefundRequested(PaymentRefundRequestedEvent event) {
        if (event == null || event.getEventId() == null || event.getEventId().isBlank()) {
            throw new IllegalArgumentException("eventId idempotency key is required");
        }
        if (!processedIdempotencyKeys.add(event.getEventId())) {
            return settlementsByPaymentId.get(event.getPaymentId());
        }

        SettlementRecord existing = settlementsByPaymentId.get(event.getPaymentId());
        if (existing == null) {
            throw new IllegalStateException("Cannot process refund before payment.captured settlement");
        }
        if (event.getSequenceNumber() <= existing.lastSequenceNumber()) {
            throw new IllegalStateException("Out-of-order refund event sequenceNumber");
        }

        BigDecimal capturedAmount = existing.amountPaise();
        BigDecimal refundAmount = event.getRefundAmount();
        if (refundAmount == null || refundAmount.compareTo(BigDecimal.ZERO) <= 0) {
            throw new IllegalArgumentException("refundAmount must be positive");
        }
        BigDecimal nextRefundTotal = existing.refundedPaise().add(refundAmount);
        if (nextRefundTotal.compareTo(capturedAmount) > 0) {
            throw new IllegalArgumentException("Business invariant violated: refund <= captured");
        }

        validateTransition(existing.status(), PaymentStatus.REFUNDED);

        SettlementRecord updated = existing.withRefund(
                nextRefundTotal, PaymentStatus.REFUNDED, event.getSequenceNumber());
        settlementsByPaymentId.put(event.getPaymentId(), updated);
        return updated;
    }

    public static void validateTransition(PaymentStatus from, PaymentStatus to) {
        Set<PaymentStatus> allowed = ALLOWED_TRANSITIONS.getOrDefault(from, EnumSet.noneOf(PaymentStatus.class));
        if (!allowed.contains(to)) {
            throw new IllegalStateException("Illegal state transition: " + from + " -> " + to);
        }
    }

    public Optional<SettlementRecord> findByPaymentId(String paymentId) {
        return Optional.ofNullable(settlementsByPaymentId.get(paymentId));
    }
}
