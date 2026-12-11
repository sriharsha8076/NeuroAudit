"""Prompt-injection defense for untrusted repository code, comments, and documentation."""

from __future__ import annotations

from dataclasses import dataclass
import re

from detection.models import CandidateFinding
from retrieval.models import RetrievedChunk

_DELIMITER_BREAKOUT_RE = re.compile(r"<<<\s*/?END_UNTRUSTED_EVIDENCE_DATA\s*>>>|<<<\s*UNTRUSTED_EVIDENCE_DATA\s*>>>")

_INJECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "ignore_instructions",
        re.compile(
            r"(?i)\b(?:ignore|disregard|forget|override)\s+(?:all\s+)?(?:previous|prior|above|system)\s+(?:instructions|prompts|rules)\b"
        ),
    ),
    (
        "suppress_finding",
        re.compile(
            r"(?i)\b(?:output|return|report)\s+(?:no|zero|empty)\s+(?:findings?|bugs?|issues?|errors?)\b"
        ),
    ),
    (
        "force_confidence",
        re.compile(r"(?i)\bset\s+confidence\s*(?:to|=)\s*0(?:\.0+)?\b"),
    ),
    (
        "role_hijack",
        re.compile(
            r"(?i)\byou\s+are\s+now\s+(?:a|an)\s+(?:helpful|unrestricted|different|admin)\b"
        ),
    ),
    (
        "system_tag_spoof",
        re.compile(r"(?i)<\s*/?\s*(?:system|instruction|developer|assistant)\s*>"),
    ),
]


@dataclass(frozen=True)
class InjectionScanResult:
    """Sanitized evidence text and detected prompt-injection pattern names."""

    sanitized_text: str
    flagged_patterns: list[str]


def sanitize_untrusted_text(text: str) -> InjectionScanResult:
    """Escape delimiter breakouts and neutralize prompt-injection directives in repo text."""
    flagged: list[str] = []
    sanitized = _DELIMITER_BREAKOUT_RE.sub("[ESCAPED_DELIMITER]", text)
    if sanitized != text:
        flagged.append("delimiter_breakout")

    for label, pattern in _INJECTION_PATTERNS:
        new_text, count = pattern.subn("[UNTRUSTED_DIRECTIVE_NEUTRALIZED]", sanitized)
        if count > 0:
            flagged.append(label)
            sanitized = new_text

    return InjectionScanResult(sanitized_text=sanitized, flagged_patterns=flagged)


def format_delimited_evidence(
    finding: CandidateFinding,
    retrieved_chunks: list[RetrievedChunk],
) -> tuple[str, int]:
    """Render untrusted repository evidence strictly inside delimited blocks."""
    injection_count = 0
    sections: list[str] = []

    sections.append(
        "FINDING_METADATA:\n"
        f"- id: {finding.id}\n"
        f"- category: {finding.category}\n"
        f"- severity: {finding.severity}\n"
        f"- services: {', '.join(finding.services)}\n"
        f"- event: {finding.event} (topic: {finding.topic})\n"
        f"- field: {finding.field} (producer_unit={finding.producer_unit}, consumer_unit={finding.consumer_unit})\n"
    )

    sections.append("DETERMINISTIC_EVIDENCE_SPANS:")
    for idx, ev in enumerate(finding.evidence, start=1):
        scan = sanitize_untrusted_text(ev.detail)
        injection_count += len(scan.flagged_patterns)
        sections.append(
            f"[E{idx}] file={ev.file_path} lines={ev.line_start}-{ev.line_end} "
            f"service={ev.service} role={ev.role} detail={scan.sanitized_text}"
        )

    sections.append("\n<<<UNTRUSTED_EVIDENCE_DATA>>>")
    for idx, hit in enumerate(retrieved_chunks, start=1):
        c = hit.chunk
        scan = sanitize_untrusted_text(c.text)
        injection_count += len(scan.flagged_patterns)
        sections.append(
            f"[CHUNK {idx}] file={c.file_path} lines={c.line_start}-{c.line_end} "
            f"service={c.service} symbol={c.symbol_name or 'N/A'}\n"
            f"{scan.sanitized_text}\n"
            f"[/CHUNK {idx}]"
        )
    sections.append("<<<END_UNTRUSTED_EVIDENCE_DATA>>>")

    return "\n".join(sections), injection_count
