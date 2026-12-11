package com.chargesphere.settlement.service;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.chargesphere.settlement.event.PaymentCapturedEvent;
import com.chargesphere.settlement.event.PaymentRefundRequestedEvent;
import com.chargesphere.settlement.model.PaymentStatus;
import com.chargesphere.settlement.model.SettlementRecord;
import java.math.BigDecimal;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

class SettlementServiceTest {

    private SettlementService service;

    @BeforeEach
    void setUp() {
        service = new SettlementService();
    }

    @Test
    void settlesCapturedPaymentIdempotentlyAndEnforcesRefundInvariant() {
        PaymentCapturedEvent cap = new PaymentCapturedEvent(
                "evt-cap-1",
                "PAY-1",
                "SESS-1",
                "ST-01",
                new BigDecimal("75000"),
                "paise",
                "CAPTURED",
                1,
                "2026-12-11T10:00:00Z",
                "UTC");

        SettlementRecord first = service.processPaymentCaptured(cap);
        SettlementRecord dup = service.processPaymentCaptured(cap);

        assertThat(first.status()).isEqualTo(PaymentStatus.SETTLED);
        assertThat(first.amountPaise()).isEqualByComparingTo("75000");
        assertThat(first.sessionId()).isEqualTo("SESS-1");
        assertThat(dup).isEqualTo(first);

        PaymentRefundRequestedEvent badRefund = new PaymentRefundRequestedEvent(
                "evt-ref-over",
                "REF-BAD",
                "PAY-1",
                "SESS-1",
                new BigDecimal("80000"),
                "paise",
                "REFUND_REQUESTED",
                2,
                "2026-12-11T10:05:00Z",
                "UTC");
        assertThatThrownBy(() -> service.processRefundRequested(badRefund))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessageContaining("refund <= captured");

        PaymentRefundRequestedEvent okRefund = new PaymentRefundRequestedEvent(
                "evt-ref-ok",
                "REF-1",
                "PAY-1",
                "SESS-1",
                new BigDecimal("50000"),
                "paise",
                "REFUND_REQUESTED",
                2,
                "2026-12-11T10:06:00Z",
                "UTC");
        SettlementRecord refunded = service.processRefundRequested(okRefund);
        assertThat(refunded.status()).isEqualTo(PaymentStatus.REFUNDED);
        assertThat(refunded.refundedPaise()).isEqualByComparingTo("50000");
    }

    @Test
    void rejectsIllegalStateTransitionsAndOutOfOrderRefunds() {
        PaymentCapturedEvent illegalTransition = new PaymentCapturedEvent(
                "evt-cap-bad",
                "PAY-BAD",
                "SESS-2",
                "ST-01",
                new BigDecimal("1000"),
                "paise",
                "INITIATED",
                1,
                "2026-12-11T10:00:00Z",
                "UTC");
        assertThatThrownBy(() -> service.processPaymentCaptured(illegalTransition))
                .isInstanceOf(IllegalStateException.class)
                .hasMessageContaining("Illegal state transition");

        PaymentRefundRequestedEvent outOfOrder = new PaymentRefundRequestedEvent(
                "evt-ref-ooo",
                "REF-OOO",
                "PAY-MISSING",
                "SESS-2",
                new BigDecimal("500"),
                "paise",
                "REFUND_REQUESTED",
                2,
                "2026-12-11T10:01:00Z",
                "UTC");
        assertThatThrownBy(() -> service.processRefundRequested(outOfOrder))
                .isInstanceOf(IllegalStateException.class)
                .hasMessageContaining("before payment.captured");
    }
}
