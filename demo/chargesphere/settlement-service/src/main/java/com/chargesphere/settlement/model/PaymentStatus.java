package com.chargesphere.settlement.model;

/** Valid ChargeSphere payment and settlement lifecycle states. */
public enum PaymentStatus {
    INITIATED,
    AUTHORIZED,
    CAPTURED,
    SETTLED,
    REFUNDED,
    FAILED
}
