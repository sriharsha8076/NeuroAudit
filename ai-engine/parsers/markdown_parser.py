"""Markdown parser extracting headings, bullet rules, and fenced code blocks."""

from __future__ import annotations

import re

from parsers.models import (
    MarkdownBulletInfo,
    MarkdownCodeBlockInfo,
    MarkdownHeadingInfo,
    ParsedMarkdownFile,
)

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_BULLET_RE = re.compile(r"^\s*(?:[-*+]|\d+\.)\s+(.+)$")
_FENCE_RE = re.compile(r"^\s*```([A-Za-z0-9_+-]*)\s*$")


def parse_markdown(content: str) -> ParsedMarkdownFile:
    """Parse Markdown headings, bullets, and code fences with exact line spans."""
    headings: list[MarkdownHeadingInfo] = []
    bullets: list[MarkdownBulletInfo] = []
    code_blocks: list[MarkdownCodeBlockInfo] = []

    in_fence = False
    fence_start = 0
    fence_lang: str | None = None

    for line_no, raw_line in enumerate(content.splitlines(), start=1):
        fence_match = _FENCE_RE.match(raw_line)
        if fence_match:
            if not in_fence:
                in_fence = True
                fence_start = line_no
                lang = fence_match.group(1).strip()
                fence_lang = lang or None
            else:
                code_blocks.append(
                    MarkdownCodeBlockInfo(
                        language=fence_lang,
                        line_start=fence_start,
                        line_end=line_no,
                    )
                )
                in_fence = False
                fence_lang = None
            continue

        if in_fence:
            continue

        heading_match = _HEADING_RE.match(raw_line)
        if heading_match:
            headings.append(
                MarkdownHeadingInfo(
                    level=len(heading_match.group(1)),
                    text=heading_match.group(2).strip(),
                    line_start=line_no,
                    line_end=line_no,
                )
            )
            continue

        bullet_match = _BULLET_RE.match(raw_line)
        if bullet_match:
            bullets.append(
                MarkdownBulletInfo(
                    text=bullet_match.group(1).strip(),
                    line_start=line_no,
                    line_end=line_no,
                )
            )

    return ParsedMarkdownFile(
        headings=headings,
        bullets=bullets,
        code_blocks=code_blocks,
    )
