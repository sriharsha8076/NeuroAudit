"""Deterministic intent router across NeuroAudit's five specialized RAG pipelines."""

from __future__ import annotations

import re

from retrieval.models import PipelineKind, RouteDecision

# (pattern, weight, description) per pipeline.
_PIPELINE_SIGNALS: dict[PipelineKind, tuple[tuple[str, float, str], ...]] = {
    "code": (
        (r"@kafkalistener|kafkatemplate|restcontroller|requestmapping", 3.0, "Spring/Kafka code symbol"),
        (r"\b[a-z]+(?:service|listener|producer|controller)\b|\b[A-Z][A-Za-z0-9]*(?:Service|Listener|Producer|Controller|Record)\b", 2.5, "Service/Java symbol reference"),
        (r"\b(implementation|implement|method|class|listener|producer|controller|java|handler|exception|calculation|service)\b", 2.0, "Source code terminology"),
        (r"\b(code|source|function|variable|constant|field_units)\b", 1.5, "Code inspection intent"),
    ),
    "contract": (
        (r"\b(openapi|swagger|json\s+schema|sql\s+ddl|application\.yml|schema\.sql|pom\.xml)\b", 3.2, "Contract/config artifact"),
        (r"\b(yaml|yml|json|schema|contract|config|configuration|properties|topic|payload|sql|ddl|table|column|check\s+constraint|dependency|serializer|endpoint)\b", 2.0, "Schema/config keyword"),
    ),
    "business": (
        (r"\b(business\s+rule|domain\s+rule|state\s+machine|business\s+invariant|domain\s+policy|refund\s*<=\s*captured)\b", 3.2, "Explicit domain policy"),
        (r"\b(rule|policy|invariant|domain|business|tariff|unit|kwh|wh|paise|rupees|timezone|utc|ist|currency|state|transition|ordering|idempotency|markdown|docs)\b", 1.8, "Business semantics keyword"),
    ),
    "historical": (
        (r"\b(past\s+incident|root\s+cause|postmortem|previous\s+fix|known\s+bug|prior\s+bug)\b", 3.5, "Historical incident phrase"),
        (r"\b(historical|history|incident|postmortem|changelog|regression|hotfix|previous|past|prior|before|fixed|remediation|patch)\b", 2.2, "Incident/fix history keyword"),
    ),
    "lineage": (
        (r"\b(impact\s+analysis|which\s+services|what\s+services|affected\s+services|downstream\s+services|upstream\s+services|event\s+flow|service\s+graph)\b", 3.5, "Lineage/impact analysis query"),
        (r"\b(lineage|graph|neo4j|upstream|downstream|impact|affected|topology|dependency|depends|chain|flow|trace|produces|consumes|architecture)\b", 2.2, "Topology/graph traversal keyword"),
    ),
}

_INTENT_LABELS: dict[PipelineKind, str] = {
    "code": "code_implementation",
    "contract": "contract_schema",
    "business": "business_policy",
    "historical": "historical_incident",
    "lineage": "service_lineage",
}

_FALLBACK_PIPELINES: tuple[PipelineKind, ...] = ("code", "contract", "business")


class RagPipelineRouter:
    """Routes analytical and diagnostic queries to the right subset of the five RAG pipelines."""

    def __init__(self, *, secondary_ratio: float = 0.35, max_pipelines: int = 3) -> None:
        self.secondary_ratio = secondary_ratio
        self.max_pipelines = max_pipelines

    def route(
        self,
        query: str,
        *,
        explicit_pipeline: PipelineKind | None = None,
        finding_category: str | None = None,
    ) -> RouteDecision:
        """Select ordered pipelines and relative weights for a query."""
        if explicit_pipeline is not None:
            return RouteDecision(
                query=query,
                selected_pipelines=[explicit_pipeline],
                pipeline_weights={explicit_pipeline: 1.0},
                intent=f"explicit_{explicit_pipeline}",
                reasons={explicit_pipeline: f"Caller explicitly filtered pipeline='{explicit_pipeline}'."},
            )

        q_low = query.lower().strip()
        scores: dict[PipelineKind, float] = {p: 0.0 for p in _PIPELINE_SIGNALS}
        reasons: dict[PipelineKind, str] = {}

        for pipeline, patterns in _PIPELINE_SIGNALS.items():
            matched_notes: list[str] = []
            for regex, weight, note in patterns:
                hits = re.findall(regex, q_low)
                if hits:
                    # Diminishing returns for multiple occurrences in the same signal tier.
                    scores[pipeline] += weight + 0.35 * min(len(hits) - 1, 3)
                    matched_notes.append(note)
            if matched_notes:
                reasons[pipeline] = "; ".join(dict.fromkeys(matched_notes))

        # Finding category can bias business/contract/lineage relevance cleanly.
        if finding_category:
            cat_low = finding_category.lower()
            if any(k in cat_low for k in ("unit", "currency", "timezone", "invariant", "state", "ordering")):
                scores["business"] += 1.0
                scores["code"] += 0.8
                reasons.setdefault("business", f"Finding category '{finding_category}' involves domain semantics")
            if "relationship" in cat_low or "ordering" in cat_low:
                scores["lineage"] += 0.9
                reasons.setdefault("lineage", f"Finding category '{finding_category}' spans cross-entity links")

        best_score = max(scores.values()) if scores else 0.0
        if best_score <= 0.0:
            weights: dict[PipelineKind, float] = {"code": 1.0, "contract": 0.7, "business": 0.6}
            return RouteDecision(
                query=query,
                selected_pipelines=list(_FALLBACK_PIPELINES),
                pipeline_weights=weights,
                intent="general_hybrid",
                reasons={
                    p: "No narrow intent keyword detected; querying core code/contract/business pipelines."
                    for p in _FALLBACK_PIPELINES
                },
            )

        threshold = max(1.0, best_score * self.secondary_ratio)
        ordered = sorted(
            (p for p, sc in scores.items() if sc >= threshold),
            key=lambda p: (-scores[p], p),
        )[: self.max_pipelines]

        weights = {p: round(scores[p] / best_score, 4) for p in ordered}
        intent = _INTENT_LABELS[ordered[0]] if len(ordered) == 1 else "multi_pipeline"
        return RouteDecision(
            query=query,
            selected_pipelines=ordered,
            pipeline_weights=weights,
            intent=intent,
            reasons={p: reasons.get(p, "Matched domain signals") for p in ordered},
        )
