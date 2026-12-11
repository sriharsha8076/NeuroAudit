"""Secret exclusion and redaction utilities for untrusted repositories."""

from __future__ import annotations

from pathlib import Path
import re

EXCLUDED_GIT_DIRS = {".git", ".svn", ".hg"}

EXCLUDED_BUILD_DIRS = {
    "target",
    "build",
    ".gradle",
    ".mvn",
    "node_modules",
    "__pycache__",
    ".venv",
    "venv",
    "env",
    "dist",
    "out",
    ".idea",
    ".vscode",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".next",
    "coverage",
}

SECRET_EXACT_FILENAMES = {
    ".env",
    ".npmrc",
    ".pypirc",
    ".netrc",
    ".htpasswd",
    "id_rsa",
    "id_dsa",
    "id_ecdsa",
    "id_ed25519",
    "credentials.json",
    "service-account.json",
    "secrets.json",
    "secrets.yml",
    "secrets.yaml",
    "secrets.properties",
    "vault.yml",
    "vault.yaml",
}

SECRET_FILE_PREFIXES = (
    ".env.",
    "id_rsa.",
    "id_dsa.",
    "id_ecdsa.",
    "id_ed25519.",
)

SECRET_EXTENSIONS = {
    ".pem",
    ".key",
    ".p12",
    ".pfx",
    ".jks",
    ".keystore",
    ".der",
}

_CONFIG_EXTENSIONS = {".json", ".yml", ".yaml", ".properties", ".toml", ".ini", ".xml"}
_SECRET_CONFIG_NAME_RE = re.compile(
    r"(?:^|[._-])(secret|secrets|credential|credentials|service[-_]?account)(?:[._-]|$)",
    re.IGNORECASE,
)

BINARY_EXTENSIONS = {
    ".class",
    ".jar",
    ".war",
    ".ear",
    ".zip",
    ".tar",
    ".gz",
    ".7z",
    ".exe",
    ".dll",
    ".so",
    ".dylib",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".ico",
    ".pdf",
    ".woff",
    ".woff2",
    ".ttf",
    ".bin",
    ".dat",
    ".sqlite",
    ".db",
}

_PEM_BLOCK_RE = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*?-----END [A-Z0-9 ]*PRIVATE KEY-----",
    re.DOTALL,
)

_KNOWN_TOKEN_RES = [
    re.compile(r"AIza[0-9A-Za-z_-]{20,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"ghp_[0-9A-Za-z]{20,}"),
    re.compile(r"github_pat_[0-9A-Za-z_]{20,}"),
    re.compile(r"xox[baprs]-[0-9A-Za-z-]{10,}"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"),
]

_BEARER_RE = re.compile(
    r"(?i)((?:authorization\s*[:=]\s*['\"]?|)\b(?:bearer|basic)\s+)([A-Za-z0-9._~+/=-]{8,})"
)

_KV_SECRET_RE = re.compile(
    r"(?i)(\b(?:password|passwd|pwd|secret|api[_-]?key|access[_-]?key|private[_-]?key|client[_-]?secret|jwt[_-]?secret|auth[_-]?token)\b\s*[:=]\s*)(['\"]?)([^\s'\"#,};()]+)\2"
)

_URI_PASSWORD_RE = re.compile(r"(://[^:\s/@]+:)([^@\s/]+)(@)")


def classify_exclusion(rel_path: str | Path) -> str | None:
    """Return an exclusion reason if rel_path must not be ingested, else None."""
    p = Path(rel_path)
    parts_lower = [part.lower() for part in p.parts]

    for part in parts_lower[:-1]:
        if part in EXCLUDED_GIT_DIRS:
            return "git_metadata"
        if part in EXCLUDED_BUILD_DIRS:
            return "build_artifact"
        if part in {".ssh", ".aws"}:
            return "secret_file"

    if not parts_lower:
        return None

    name_lower = p.name.lower()
    suffix_lower = p.suffix.lower()

    if name_lower in EXCLUDED_GIT_DIRS:
        return "git_metadata"
    if name_lower in EXCLUDED_BUILD_DIRS:
        return "build_artifact"

    if (
        name_lower in SECRET_EXACT_FILENAMES
        or name_lower.startswith(SECRET_FILE_PREFIXES)
        or suffix_lower in SECRET_EXTENSIONS
        or (suffix_lower in _CONFIG_EXTENSIONS and _SECRET_CONFIG_NAME_RE.search(p.stem))
    ):
        return "secret_file"

    if suffix_lower in BINARY_EXTENSIONS:
        return "binary_artifact"

    return None


def redact_secrets(text: str) -> tuple[str, int]:
    """Redact secret-like literals from text and return (redacted_text, count)."""
    count = 0

    def _sub_count(pattern: re.Pattern[str], repl, value: str) -> str:
        nonlocal count
        new_value, n = pattern.subn(repl, value)
        count += n
        return new_value

    result = _sub_count(_PEM_BLOCK_RE, "REDACTED_PRIVATE_KEY", text)
    for pat in _KNOWN_TOKEN_RES:
        result = _sub_count(pat, "REDACTED_TOKEN", result)

    result = _sub_count(_BEARER_RE, r"\1REDACTED_SECRET", result)
    result = _sub_count(_URI_PASSWORD_RE, r"\1REDACTED_SECRET\3", result)

    def _kv_replacer(match: re.Match[str]) -> str:
        nonlocal count
        prefix, quote, val = match.group(1), match.group(2), match.group(3)
        # Preserve Spring/env placeholder expressions (${...}), booleans, and empty/null markers.
        if (
            val.startswith("${")
            or val.startswith("<")
            or val.lower() in {"null", "none", "true", "false", "changeme", '""', "''"}
            or len(val) < 4
        ):
            return match.group(0)
        count += 1
        return f"{prefix}{quote}REDACTED_SECRET{quote}"

    result = _KV_SECRET_RE.sub(_kv_replacer, result)
    return result, count
