"""SQL DDL parser extracting table schemas, columns, and constraints with line spans."""

from __future__ import annotations

import re

from parsers.models import ParsedSqlFile, SqlColumnInfo, SqlTableInfo

_CREATE_TABLE_RE = re.compile(
    r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?([`\"\w.]+)\s*\(",
    re.IGNORECASE,
)

_TABLE_CONSTRAINT_PREFIXES = (
    "PRIMARY KEY",
    "FOREIGN KEY",
    "UNIQUE",
    "CHECK",
    "CONSTRAINT",
)


def _split_top_level_commas(body: str) -> list[tuple[str, int]]:
    """Split SQL column/constraint clauses by top-level commas, tracking offset."""
    items: list[tuple[str, int]] = []
    depth = 0
    in_quote: str | None = None
    start = 0
    for idx, ch in enumerate(body):
        if ch in {"'", '"'}:
            if in_quote == ch:
                in_quote = None
            elif in_quote is None:
                in_quote = ch
        elif in_quote is None:
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth = max(0, depth - 1)
            elif ch == "," and depth == 0:
                chunk = body[start:idx]
                if chunk.strip():
                    items.append((chunk, start))
                start = idx + 1
    tail = body[start:]
    if tail.strip():
        items.append((tail, start))
    return items


def _find_matching_paren(content: str, open_idx: int) -> int:
    depth = 0
    in_quote: str | None = None
    for idx in range(open_idx, len(content)):
        ch = content[idx]
        if ch in {"'", '"'}:
            if in_quote == ch:
                in_quote = None
            elif in_quote is None:
                in_quote = ch
        elif in_quote is None:
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    return idx
    return len(content) - 1


def _strip_sql_comments(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
    lines = [re.sub(r"--.*$", "", ln) for ln in text.splitlines()]
    return "\n".join(lines).strip()


def parse_sql(content: str) -> ParsedSqlFile:
    """Parse CREATE TABLE DDL statements into structured tables and columns."""
    tables: list[SqlTableInfo] = []

    for match in _CREATE_TABLE_RE.finditer(content):
        table_name = match.group(1).strip('`"')
        open_paren = match.end() - 1
        close_paren = _find_matching_paren(content, open_paren)
        body = content[open_paren + 1 : close_paren]

        table_start_line = content[: match.start()].count("\n") + 1
        table_end_line = content[: close_paren + 1].count("\n") + 1

        columns: list[SqlColumnInfo] = []
        constraints: list[str] = []

        body_base_offset = open_paren + 1
        for raw_clause, rel_offset in _split_top_level_commas(body):
            cleaned = _strip_sql_comments(raw_clause)
            if not cleaned:
                continue
            leading_ws = len(raw_clause) - len(raw_clause.lstrip())
            abs_start = body_base_offset + rel_offset + leading_ws
            abs_end = body_base_offset + rel_offset + len(raw_clause.rstrip())
            ls = content[:abs_start].count("\n") + 1
            le = max(ls, content[:abs_end].count("\n") + 1)

            upper = cleaned.upper()
            if upper.startswith(_TABLE_CONSTRAINT_PREFIXES):
                constraints.append(" ".join(cleaned.split()))
                continue

            col_match = re.match(
                r'^([`"\w]+)\s+([A-Za-z0-9_]+(?:\s*\([^)]*\))?)(.*)$',
                " ".join(cleaned.split()),
            )
            if col_match:
                col_name = col_match.group(1).strip('`"')
                col_type = col_match.group(2).strip()
                rest = col_match.group(3).strip()
                col_constraints = [rest] if rest else []
                columns.append(
                    SqlColumnInfo(
                        name=col_name,
                        data_type=col_type,
                        constraints=col_constraints,
                        line_start=ls,
                        line_end=le,
                    )
                )

        tables.append(
            SqlTableInfo(
                table_name=table_name,
                columns=columns,
                constraints=constraints,
                line_start=table_start_line,
                line_end=table_end_line,
            )
        )

    return ParsedSqlFile(tables=tables)
