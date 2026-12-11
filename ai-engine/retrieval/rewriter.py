"""Query rewriting for natural-language RAG queries and CandidateFinding investigations."""

from __future__ import annotations

import re

from detection.models import CandidateFinding
from retrieval.models import QueryRewriteResult

# Domain abbreviation & semantic synonym expansions tailored for Spring Boot microservices.
_DOMAIN_EXPANSIONS: tuple[tuple[str, str, str], ...] = (
    (r"\bwh\b|\bkwh\b|\bunit\s+mismatch\b", "energy unit conversion", "energy Wh kWh tariff factor"),
    (r"\binr\b|\bpaise\b|\brupees?\b|\bcurrency\b", "currency unit conversion", "paise rupees amount CurrencyUnit factor 100"),
    (r"\btz\b|\btimezone\b|\bist\b|\butc\b", "timezone alignment", "ZoneOffset UTC ZoneId Asia/Kolkata capturedAt"),
    (r"\bstate\s+machine\b|\btransition\b|\bstatus\b", "lifecycle state transition", "PaymentStatus validateTransition ALLOWED_TRANSITIONS"),
    (r"\border(?:ing)?\b|\bsequence\b", "event ordering validation", "sequenceNumber EVENT_ORDERING prior record"),
    (r"\bidempoten\w*\b|\bduplicate\b|\bdedup\w*\b", "idempotency deduplication", "processedIdempotencyKeys eventId idempotencyKey"),
    (r"\brelationship\b|\bforeign\s+key\b|\bsessionid\b|\bstationid\b", "entity relationship binding", "sessionId stationId paymentId foreign key reference"),
    (r"\binvariant\b|\brefund\b", "refund <= captured invariant", "refundAmount capturedAmount compareTo CHECK constraint"),
    (r"\bkafka\b|\btopic\b|\blistener\b", "Spring Kafka messaging", "KafkaListener KafkaTemplate topic serialized event"),
)

_STOPWORDS = frozenset(
    {
        "the", "is", "are", "was", "were", "a", "an", "in", "on", "of", "for",
        "to", "with", "how", "what", "why", "which", "when", "does", "do", "and", "or",
    }
)


class RagQueryRewriter:
    """Rewrites concise user queries and semantic findings into high-recall multi-angle queries."""

    @staticmethod
    def _clean(text: str) -> str:
        return " ".join(text.split()).strip()

    def rewrite_query(
        self,
        query: str,
        *,
        service: str | None = None,
        event: str | None = None,
        field: str | None = None,
        max_queries: int = 3,
    ) -> QueryRewriteResult:
        """Expand an analytical query into domain-normalized, code, and contract variants."""
        base = self._clean(query)
        q_low = base.lower()

        expansions: list[str] = []
        expansion_tokens: list[str] = []
        for pattern, label, extra_terms in _DOMAIN_EXPANSIONS:
            if re.search(pattern, q_low):
                expansions.append(label)
                expansion_tokens.append(extra_terms)

        context_hints = " ".join(h for h in (service, event, field) if h)
        rewrites: list[str] = []

        # 1. Domain-expanded semantic rewrite
        if expansion_tokens or context_hints:
            rewrites.append(self._clean(f"{base} {context_hints} {' '.join(expansion_tokens)}"))
        else:
            core_terms = [
                tok for tok in re.findall(r"[A-Za-z0-9_.-]+", base) if tok.lower() not in _STOPWORDS
            ]
            rewrites.append(self._clean(" ".join(core_terms) or base))

        # 2. Spring Boot code-angle rewrite
        code_angle = self._clean(
            f"{context_hints} {base} service method listener producer consumer @KafkaListener KafkaTemplate"
        )
        rewrites.append(code_angle)

        # 3. Contract / policy-angle rewrite
        contract_angle = self._clean(
            f"{context_hints} {base} schema yaml sql check domain rules invariant"
        )
        rewrites.append(contract_angle)

        deduped: list[str] = []
        for candidate in rewrites:
            if candidate and candidate.lower() != q_low and candidate not in deduped:
                deduped.append(candidate)
        if not deduped and base:
            deduped.append(base)

        return QueryRewriteResult(
            original_query=query,
            rewritten_queries=deduped[:max_queries],
            applied_expansions=expansions,
        )

    def rewrite_finding(self, finding: CandidateFinding) -> list[str]:
        """Generate focused producer, consumer, and rule/contract queries from a finding."""
        producer = finding.services[0] if finding.services else ""
        consumer = finding.services[-1] if len(finding.services) > 1 else ""
        category_hint = finding.category.lower().replace("_", " ")

        queries = [
            f"{producer} {finding.event} {finding.field} {finding.producer_unit} producer {category_hint}".strip(),
            f"{consumer} {finding.event} {finding.field} {finding.consumer_unit} consumer listener {category_hint}".strip(),
            f"{finding.topic} {finding.field} {finding.producer_unit} {finding.consumer_unit} {category_hint}".strip(),
        ]
        deduped: list[str] = []
        for q in queries:
            normalized = self._clean(q)
            if normalized and normalized not in deduped:
                deduped.append(normalized)
        return deduped
