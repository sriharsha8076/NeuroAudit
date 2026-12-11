"""Deterministic unit compatibility and scale-impact rules."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from project_intelligence.units import normalize_unit, unit_category

# Canonical conversion factors relative to each domain's base unit.
_SCALE_TO_BASE: dict[str, tuple[str, float]] = {
    "Wh": ("energy", 1.0),
    "kWh": ("energy", 1_000.0),
    "MWh": ("energy", 1_000_000.0),
    "cents": ("currency_usd", 0.01),
    "USD": ("currency_usd", 1.0),
    "paise": ("currency_inr", 0.01),
    "rupees": ("currency_inr", 1.0),
    "INR": ("currency_inr", 1.0),
    "ms": ("time", 0.001),
    "seconds": ("time", 1.0),
}


@dataclass(frozen=True)
class UnitComparison:
    """Result of comparing a producer unit against a consumer unit."""

    is_mismatch: bool
    producer_unit: str
    consumer_unit: str
    category: str | None
    scale_factor: float | None
    severity: Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"]
    reason: str


def evaluate_unit_pair(
    producer_unit_raw: str | None,
    consumer_unit_raw: str | None,
) -> UnitComparison | None:
    """Compare producer vs consumer units; return UnitComparison if mismatch, else None."""
    p_unit = normalize_unit(producer_unit_raw) or producer_unit_raw
    c_unit = normalize_unit(consumer_unit_raw) or consumer_unit_raw
    if not p_unit or not c_unit:
        return None
    if p_unit == c_unit:
        return None

    p_cat = unit_category(p_unit)
    c_cat = unit_category(c_unit)

    # Timezone mismatches are handled exclusively by S13b (`TIMEZONE_MISMATCH`).
    if p_cat == "timezone" or c_cat == "timezone":
        return None

    # Check equivalent currency aliases like INR == rupees if both denote rupees.
    if {p_unit, c_unit} == {"INR", "rupees"}:
        return None

    scale_factor: float | None = None
    severity: Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"] = "HIGH"

    if p_unit in _SCALE_TO_BASE and c_unit in _SCALE_TO_BASE:
        p_domain, p_mult = _SCALE_TO_BASE[p_unit]
        c_domain, c_mult = _SCALE_TO_BASE[c_unit]
        if p_domain == c_domain and p_mult > 0:
            scale_factor = c_mult / p_mult
            magnitude = max(scale_factor, 1.0 / scale_factor)
            if magnitude >= 100.0:
                severity = "CRITICAL"
            reason = (
                f"Producer emits '{p_unit}' while consumer interprets value as '{c_unit}' "
                f"(magnitude factor {magnitude:g}x without conversion)."
            )
        else:
            severity = "CRITICAL"
            reason = (
                f"Incompatible unit domains: producer emits '{p_unit}' while consumer expects '{c_unit}'."
            )
    else:
        reason = (
            f"Producer unit '{p_unit}' does not match consumer expected unit '{c_unit}'."
        )

    return UnitComparison(
        is_mismatch=True,
        producer_unit=p_unit,
        consumer_unit=c_unit,
        category=p_cat or c_cat,
        scale_factor=scale_factor,
        severity=severity,
        reason=reason,
    )
