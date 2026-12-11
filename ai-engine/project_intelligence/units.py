"""Deterministic unit normalization and extraction from code, schemas, and comments."""

from __future__ import annotations

import re

_UNIT_CANONICAL = {
    "mwh": "MWh",
    "kwh": "kWh",
    "wh": "Wh",
    "usd": "USD",
    "inr": "INR",
    "eur": "EUR",
    "paise": "paise",
    "rupees": "rupees",
    "rupee": "rupees",
    "cents": "cents",
    "cent": "cents",
    "ms": "ms",
    "millisecond": "ms",
    "milliseconds": "ms",
    "s": "seconds",
    "sec": "seconds",
    "secs": "seconds",
    "second": "seconds",
    "seconds": "seconds",
    "utc": "UTC",
    "ist": "IST",
}

_UNIT_CATEGORY = {
    "MWh": "energy",
    "kWh": "energy",
    "Wh": "energy",
    "USD": "currency",
    "INR": "currency",
    "EUR": "currency",
    "paise": "currency",
    "rupees": "currency",
    "cents": "currency",
    "ms": "time",
    "seconds": "time",
    "UTC": "timezone",
    "IST": "timezone",
}

_EXPLICIT_CONTEXT_UNITS = (
    "MWh|kWh|Wh|paise|rupees|INR|USD|EUR|cents|milliseconds|ms|seconds|UTC|IST"
)

_CONTEXT_UNIT_RE = re.compile(
    rf"\b(?:in|as|measured in|expected in|expressed in|unit\s*[:=]?)\s*(?:\([^)]*\))?\s*({_EXPLICIT_CONTEXT_UNITS})\b",
    re.IGNORECASE,
)

# Standalone unit tokens (longest-first so kWh never matches Wh). Ignore ambiguous 's'.
_STANDALONE_UNIT_RE = re.compile(
    r"\b(MWh|kWh|Wh|paise|rupees|INR|USD|EUR|cents|milliseconds|ms|seconds|UTC|IST)\b"
)

_MEASURED_FIELD_BY_CATEGORY = {
    "energy": ("energy", "kwh", "power", "consumption"),
    "currency": ("amount", "price", "cost", "total", "fee", "refund", "payment", "tariff"),
    "time": ("duration", "latency", "timeout", "ttl", "timestamp", "elapsed"),
    "timezone": ("timestamp", "time", "createdat", "billedat", "occurredat"),
}


def normalize_unit(raw: str | None) -> str | None:
    """Normalize a raw unit literal or token into canonical notation."""
    if raw is None:
        return None
    cleaned = raw.strip().strip('"').strip("'").strip()
    if not cleaned:
        return None
    return _UNIT_CANONICAL.get(cleaned.lower())


def unit_category(unit: str | None) -> str | None:
    """Return semantic domain category (energy, currency, time, timezone) for a canonical unit."""
    if not unit:
        return None
    return _UNIT_CATEGORY.get(unit)


def split_identifier_tokens(identifier: str) -> list[str]:
    """Split camelCase, PascalCase, snake_case, and kebab-case names into lowercase tokens."""
    step1 = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", identifier)
    parts = re.split(r"[_\-.\/\s]+", step1)
    return [p.lower() for p in parts if p]


def extract_unit_from_name(name: str) -> str | None:
    """Extract a unit from identifier suffixes like energyKwh, amount_paise, tariff-per-kwh."""
    tokens = split_identifier_tokens(name)
    if not tokens:
        return None

    # Check final token first (ignoring bare 's' which is commonly plural).
    last = tokens[-1]
    if last != "s":
        unit = _UNIT_CANONICAL.get(last)
        if unit is not None:
            return unit

    # Check `per_<unit>` patterns such as `tariff_per_kwh`.
    for idx in range(len(tokens) - 1):
        if tokens[idx] == "per":
            unit = _UNIT_CANONICAL.get(tokens[idx + 1])
            if unit is not None:
                return unit

    return None


def extract_unit_from_comment(comment: str | None) -> str | None:
    """Extract a canonical unit from Javadoc or inline comments."""
    if not comment:
        return None
    m = _CONTEXT_UNIT_RE.search(comment)
    if m:
        return normalize_unit(m.group(1))
    m2 = _STANDALONE_UNIT_RE.search(comment)
    if m2:
        return normalize_unit(m2.group(1))
    return None


def match_field_for_unit(
    unit: str,
    candidate_fields: list[str],
    hint_name: str = "",
) -> str | None:
    """Match a discovered unit clue to the best corresponding event field."""
    cat = unit_category(unit)
    if cat is None or not candidate_fields:
        return None

    lower_map = {f.lower(): f for f in candidate_fields}

    # 1. Exact overlap between identifier tokens in hint_name and candidate field names.
    hint_tokens = set(split_identifier_tokens(hint_name))
    for f in candidate_fields:
        f_tokens = set(split_identifier_tokens(f))
        if f_tokens & hint_tokens:
            return f

    # 2. Match by semantic domain keywords (e.g., energy unit -> energy field).
    keywords = _MEASURED_FIELD_BY_CATEGORY.get(cat, ())
    for kw in keywords:
        for f_low, f_orig in lower_map.items():
            if kw in f_low:
                return f_orig

    return None
