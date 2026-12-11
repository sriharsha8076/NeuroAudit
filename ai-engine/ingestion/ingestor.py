"""Repository ingestion (directory, ZIP archive, and GitHub clone) with safety guards."""

from __future__ import annotations

from collections import Counter
import hashlib
import io
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import tempfile
from typing import Callable
import uuid
import zipfile

from pydantic import BaseModel, Field

from config import Settings, get_settings
from ingestion.secrets import classify_exclusion, redact_secrets
from parsers.models import ParsedDocument
from parsers.router import parse_file

_GITHUB_URL_RE = re.compile(
    r"^https://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?$"
)
_GIT_REF_RE = re.compile(r"^[A-Za-z0-9._/-]+$")


class IngestionError(ValueError):
    """Raised when repository input fails validation or safety constraints."""


class ExcludedFileEntry(BaseModel):
    """Metadata record of an excluded repository path (contents never read)."""

    path: str
    reason: str


class IngestedFileEntry(BaseModel):
    """Inventory record and parsed metadata for an ingested source/config file."""

    path: str
    file_type: str
    size_bytes: int
    line_count: int
    sha256: str
    redactions_applied: int = 0
    parsed: ParsedDocument
    content: str | None = Field(default=None, exclude=True)


class IngestionInventory(BaseModel):
    """Complete file inventory produced by repository ingestion."""

    workspace_id: str
    project_id: str | None = None
    source_type: str
    source_ref: str
    total_scanned: int
    included_count: int
    excluded_count: int
    excluded_by_reason: dict[str, int] = Field(default_factory=dict)
    excluded_files: list[ExcludedFileEntry] = Field(default_factory=list)
    redactions_applied: int = 0
    files: list[IngestedFileEntry] = Field(default_factory=list)


def validate_github_url(repo_url: str) -> str:
    """Validate and normalize a public HTTPS GitHub repository URL."""
    cleaned = repo_url.strip()
    match = _GITHUB_URL_RE.match(cleaned)
    if not match or ".." in cleaned:
        raise IngestionError(
            "Invalid GitHub URL; expected https://github.com/<owner>/<repo>"
        )
    owner, repo = match.group(1), match.group(2)
    return f"https://github.com/{owner}/{repo}.git"


def validate_git_ref(branch: str) -> str:
    """Validate a git branch/tag name against flag injection and traversal."""
    cleaned = branch.strip()
    if (
        not cleaned
        or cleaned.startswith("-")
        or ".." in cleaned
        or not _GIT_REF_RE.match(cleaned)
    ):
        raise IngestionError("Invalid git branch or tag reference")
    return cleaned


def _record_exclusion(
    excluded_files: list[ExcludedFileEntry],
    reason_counts: Counter[str],
    rel_posix: str,
    reason: str,
) -> None:
    excluded_files.append(ExcludedFileEntry(path=rel_posix, reason=reason))
    reason_counts[reason] += 1


def _handle_remove_readonly(func, path, exc_info) -> None:
    os.chmod(path, stat.S_IWRITE)
    func(path)


def ingest_directory(
    root_dir: Path,
    *,
    source_type: str = "directory",
    source_ref: str = "",
    project_id: str | None = None,
    settings: Settings | None = None,
    pre_excluded: list[ExcludedFileEntry] | None = None,
) -> IngestionInventory:
    """Walk an isolated workspace directory, filter secrets/build artifacts, and parse files."""
    cfg = settings or get_settings()
    resolved_root = root_dir.resolve()
    if not resolved_root.is_dir():
        raise IngestionError(f"Ingestion path is not a directory: {root_dir}")

    excluded_files: list[ExcludedFileEntry] = list(pre_excluded or [])
    reason_counts: Counter[str] = Counter(entry.reason for entry in excluded_files)
    included_files: list[IngestedFileEntry] = []
    total_redactions = 0

    for dirpath, dirnames, filenames in os.walk(resolved_root, followlinks=False):
        current_dir = Path(dirpath)
        rel_dir = current_dir.relative_to(resolved_root)

        # Prune excluded or symlinked directories before descending.
        kept_dirs: list[str] = []
        for dname in sorted(dirnames):
            full_d = current_dir / dname
            rel_d = (rel_dir / dname) if rel_dir != Path(".") else Path(dname)
            rel_posix = rel_d.as_posix() + "/"
            if full_d.is_symlink():
                _record_exclusion(excluded_files, reason_counts, rel_posix, "symlink")
                continue
            reason = classify_exclusion(rel_d)
            if reason is not None:
                _record_exclusion(excluded_files, reason_counts, rel_posix, reason)
                continue
            kept_dirs.append(dname)
        dirnames[:] = kept_dirs

        for fname in sorted(filenames):
            full_f = current_dir / fname
            rel_f = (rel_dir / fname) if rel_dir != Path(".") else Path(fname)
            rel_posix = rel_f.as_posix()

            if full_f.is_symlink():
                _record_exclusion(excluded_files, reason_counts, rel_posix, "symlink")
                continue

            # Ensure resolved path remains strictly inside workspace root.
            try:
                full_f.resolve().relative_to(resolved_root)
            except ValueError:
                _record_exclusion(excluded_files, reason_counts, rel_posix, "path_escape")
                continue

            reason = classify_exclusion(rel_f)
            if reason is not None:
                _record_exclusion(excluded_files, reason_counts, rel_posix, reason)
                continue

            size_bytes = full_f.stat().st_size
            if size_bytes > cfg.max_file_bytes:
                _record_exclusion(excluded_files, reason_counts, rel_posix, "oversized_file")
                continue

            raw_bytes = full_f.read_bytes()
            if b"\x00" in raw_bytes:
                _record_exclusion(excluded_files, reason_counts, rel_posix, "binary_artifact")
                continue

            try:
                raw_text = raw_bytes.decode("utf-8")
            except UnicodeDecodeError:
                _record_exclusion(excluded_files, reason_counts, rel_posix, "binary_artifact")
                continue

            redacted_text, file_redactions = redact_secrets(raw_text)
            total_redactions += file_redactions
            parsed = parse_file(rel_posix, redacted_text)

            included_files.append(
                IngestedFileEntry(
                    path=rel_posix,
                    file_type=parsed.file_type,
                    size_bytes=size_bytes,
                    line_count=len(redacted_text.splitlines()),
                    sha256=hashlib.sha256(raw_bytes).hexdigest(),
                    redactions_applied=file_redactions,
                    parsed=parsed,
                    content=redacted_text,
                )
            )

            if len(included_files) > cfg.max_files:
                raise IngestionError(
                    f"Repository exceeds maximum ingested file limit ({cfg.max_files})"
                )

    total_scanned = len(included_files) + len(excluded_files)
    return IngestionInventory(
        workspace_id=uuid.uuid4().hex[:12],
        project_id=project_id,
        source_type=source_type,
        source_ref=source_ref,
        total_scanned=total_scanned,
        included_count=len(included_files),
        excluded_count=len(excluded_files),
        excluded_by_reason=dict(reason_counts),
        excluded_files=excluded_files,
        redactions_applied=total_redactions,
        files=included_files,
    )


def _validate_zip_member_path(filename: str) -> PurePosixPath:
    normalized = filename.replace("\\", "/")
    if (
        not normalized
        or normalized.startswith("/")
        or (len(normalized) >= 2 and normalized[1] == ":")
    ):
        raise IngestionError(f"Unsafe absolute path in ZIP archive: {filename}")
    pure = PurePosixPath(normalized)
    if ".." in pure.parts:
        raise IngestionError(f"Path traversal detected in ZIP archive: {filename}")
    return pure


def ingest_zip_bytes(
    data: bytes,
    *,
    source_name: str = "upload.zip",
    project_id: str | None = None,
    settings: Settings | None = None,
) -> IngestionInventory:
    """Safely extract a ZIP archive into a temporary workspace and ingest its files."""
    cfg = settings or get_settings()
    if len(data) > cfg.max_zip_bytes:
        raise IngestionError(f"ZIP payload exceeds {cfg.max_zip_bytes} byte limit")

    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise IngestionError("Invalid ZIP archive") from exc

    pre_excluded: list[ExcludedFileEntry] = []
    cfg.workspace_root.mkdir(parents=True, exist_ok=True)

    with zf, tempfile.TemporaryDirectory(
        prefix="neuroaudit_zip_", dir=cfg.workspace_root
    ) as tmpdir:
        workspace = Path(tmpdir).resolve()
        total_uncompressed = 0
        member_count = 0

        for info in zf.infolist():
            member_count += 1
            if member_count > cfg.max_files * 4:
                raise IngestionError("ZIP archive contains too many entries")

            # Reject symlinks stored inside ZIP archives.
            mode = (info.external_attr >> 16) & 0o170000
            if mode == 0o120000:
                raise IngestionError(f"Symlink entry not allowed in ZIP: {info.filename}")

            pure = _validate_zip_member_path(info.filename)
            if info.is_dir():
                continue

            total_uncompressed += info.file_size
            if total_uncompressed > cfg.max_uncompressed_bytes:
                raise IngestionError("ZIP archive exceeds uncompressed size limit")

            rel_path = Path(*pure.parts)
            reason = classify_exclusion(rel_path)
            if reason is not None:
                pre_excluded.append(ExcludedFileEntry(path=pure.as_posix(), reason=reason))
                continue

            dest = (workspace / rel_path).resolve()
            try:
                dest.relative_to(workspace)
            except ValueError as exc:
                raise IngestionError(f"ZIP entry escapes workspace: {info.filename}") from exc

            dest.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info, "r") as src, dest.open("wb") as dst:
                shutil.copyfileobj(src, dst)

        return ingest_directory(
            workspace,
            source_type="zip",
            source_ref=Path(source_name).name,
            project_id=project_id,
            settings=cfg,
            pre_excluded=pre_excluded,
        )


def _default_git_clone(
    repo_url: str,
    dest_dir: Path,
    branch: str | None,
    timeout_seconds: int,
) -> None:
    cmd = ["git", "clone", "--depth", "1", "--single-branch"]
    if branch is not None:
        cmd.extend(["--branch", branch])
    cmd.extend(["--", repo_url, str(dest_dir)])

    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"

    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=timeout_seconds,
        env=env,
        check=False,
    )
    if proc.returncode != 0:
        raise IngestionError(f"git clone failed: {proc.stderr.strip() or 'unknown error'}")


def ingest_github_repo(
    repo_url: str,
    *,
    branch: str | None = None,
    project_id: str | None = None,
    settings: Settings | None = None,
    clone_fn: Callable[[str, Path, str | None, int], None] | None = None,
) -> IngestionInventory:
    """Shallow-clone a GitHub repository into a temporary workspace, strip .git, and ingest."""
    cfg = settings or get_settings()
    normalized_url = validate_github_url(repo_url)
    validated_branch = validate_git_ref(branch) if branch is not None else None

    cfg.workspace_root.mkdir(parents=True, exist_ok=True)
    runner = clone_fn or _default_git_clone

    with tempfile.TemporaryDirectory(
        prefix="neuroaudit_git_", dir=cfg.workspace_root
    ) as tmpdir:
        repo_dir = Path(tmpdir) / "repo"
        try:
            runner(
                normalized_url,
                repo_dir,
                validated_branch,
                cfg.git_clone_timeout_seconds,
            )
        except subprocess.TimeoutExpired as exc:
            raise IngestionError("git clone timed out") from exc

        pre_excluded: list[ExcludedFileEntry] = []
        git_dir = repo_dir / ".git"
        if git_dir.exists():
            pre_excluded.append(ExcludedFileEntry(path=".git/", reason="git_metadata"))
            shutil.rmtree(git_dir, onerror=_handle_remove_readonly)

        return ingest_directory(
            repo_dir,
            source_type="github",
            source_ref=normalized_url,
            project_id=project_id,
            settings=cfg,
            pre_excluded=pre_excluded,
        )
