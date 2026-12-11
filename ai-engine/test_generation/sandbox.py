"""Hardened disposable Docker sandbox executor for generated verification tests."""

from __future__ import annotations

from functools import lru_cache
import os
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import time
from typing import Callable

from config import Settings, get_settings
from detection.models import CandidateFinding
from ingestion.ingestor import IngestionError, _validate_zip_member_path
from ingestion.secrets import classify_exclusion, redact_secrets
from test_generation.generator import generate_regression_test
from test_generation.models import GeneratedRegressionTest, SandboxExecutionResult


@lru_cache(maxsize=4)
def _detect_container_mount_source(container_workspace: str) -> str:
    """Resolve host mount source path when running ai-engine inside a container (DooD)."""
    if not Path("/.dockerenv").exists():
        return ""
    hostname = socket.gethostname().strip()
    if not hostname:
        return ""
    try:
        proc = subprocess.run(
            [
                "docker",
                "inspect",
                "--format",
                "{{range .Mounts}}{{println .Destination \"|\" .Source}}{{end}}",
                hostname,
            ],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except OSError:
        return ""
    if proc.returncode != 0:
        return ""
    target = container_workspace.rstrip("/")
    for line in proc.stdout.splitlines():
        if "|" not in line:
            continue
        dest, src = (part.strip() for part in line.split("|", 1))
        if dest.rstrip("/") == target and src:
            return src
    return ""


def resolve_host_mount_path(container_path: Path, settings: Settings) -> str:
    """Translate container workspace paths to host Docker daemon paths when needed."""
    resolved = container_path.resolve()
    host_root = settings.sandbox_host_workspace_root.strip() or _detect_container_mount_source(
        str(settings.workspace_root)
    )
    if not host_root:
        return str(resolved)
    try:
        rel = resolved.relative_to(settings.workspace_root.resolve()).as_posix()
    except ValueError:
        return str(resolved)
    base = host_root.rstrip("/\\")
    return f"{base}/{rel}" if rel and rel != "." else base


def build_docker_run_command(
    repo_dir: Path,
    test_dir: Path,
    test_filename: str,
    settings: Settings,
) -> list[str]:
    """Build disposable, network-disabled, read-only, resource-limited docker run command."""
    repo_mount = resolve_host_mount_path(repo_dir, settings)
    test_mount = resolve_host_mount_path(test_dir, settings)
    return [
        "docker",
        "run",
        "--rm",
        "--network=none",
        "--read-only",
        "--tmpfs",
        "/tmp:rw,noexec,nosuid,size=64m",
        "--cpus",
        str(settings.sandbox_cpu_limit),
        "--memory",
        str(settings.sandbox_memory_limit),
        "--pids-limit",
        "128",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges:true",
        "-v",
        f"{repo_mount}:/workspace/repo:ro",
        "-v",
        f"{test_mount}:/workspace/tests:ro",
        settings.sandbox_image,
        "-s",
        f"/workspace/tests/{test_filename}",
    ]


def prepare_safe_repo_copy(source_dir: Path, dest_dir: Path) -> None:
    """Copy source files into dest_dir while excluding secrets, .git, and build artifacts."""
    resolved_src = source_dir.resolve()
    dest_dir.mkdir(parents=True, exist_ok=True)
    for dirpath, dirnames, filenames in os.walk(resolved_src, followlinks=False):
        cur = Path(dirpath)
        rel_dir = cur.relative_to(resolved_src)
        kept: list[str] = []
        for d in sorted(dirnames):
            full_d = cur / d
            rel_d = (rel_dir / d) if rel_dir != Path(".") else Path(d)
            if full_d.is_symlink() or classify_exclusion(rel_d) is not None:
                continue
            kept.append(d)
        dirnames[:] = kept

        for f in sorted(filenames):
            full_f = cur / f
            rel_f = (rel_dir / f) if rel_dir != Path(".") else Path(f)
            if full_f.is_symlink() or classify_exclusion(rel_f) is not None:
                continue
            target = dest_dir / rel_f
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(full_f, target)


def _extract_safe_zip_copy(
    zip_bytes: bytes,
    dest_dir: Path,
    settings: Settings,
) -> None:
    import io
    import zipfile

    if len(zip_bytes) > settings.max_zip_bytes:
        raise IngestionError("ZIP payload exceeds size limit")

    try:
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes))
    except zipfile.BadZipFile as exc:
        raise IngestionError("Invalid ZIP archive") from exc

    total_uncompressed = 0
    with zf:
        for info in zf.infolist():
            mode = (info.external_attr >> 16) & 0o170000
            if mode == 0o120000:
                raise IngestionError(f"Symlink entry not allowed in ZIP: {info.filename}")
            pure = _validate_zip_member_path(info.filename)
            if info.is_dir():
                continue
            total_uncompressed += info.file_size
            if total_uncompressed > settings.max_uncompressed_bytes:
                raise IngestionError("ZIP archive exceeds uncompressed limit")
            rel_path = Path(*pure.parts)
            if classify_exclusion(rel_path) is not None:
                continue
            target = (dest_dir / rel_path).resolve()
            target.relative_to(dest_dir.resolve())
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info, "r") as src, target.open("wb") as dst:
                shutil.copyfileobj(src, dst)


def _default_docker_runner(
    cmd: list[str], timeout_seconds: int
) -> tuple[int, str, str, bool]:
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
        return proc.returncode, proc.stdout, proc.stderr, False
    except subprocess.TimeoutExpired as exc:
        out = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        err = exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
        return 124, out, f"{err}\nSandbox execution timed out after {timeout_seconds}s".strip(), True


def run_test_in_sandbox(
    repo_dir: Path,
    test: GeneratedRegressionTest,
    *,
    settings: Settings | None = None,
    runner_fn: Callable[[list[str], int], tuple[int, str, str, bool]] | None = None,
) -> SandboxExecutionResult:
    """Execute generated test inside a disposable Docker sandbox against a read-only repo copy."""
    cfg = settings or get_settings()
    cfg.workspace_root.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(
        prefix="neuroaudit_sandbox_", dir=cfg.workspace_root
    ) as tmpdir:
        tmp_path = Path(tmpdir)
        safe_repo = tmp_path / "repo"
        test_dir = tmp_path / "tests"
        test_dir.mkdir(parents=True, exist_ok=True)

        prepare_safe_repo_copy(repo_dir, safe_repo)
        (test_dir / test.contract_test_filename).write_text(
            test.contract_test_code, encoding="utf-8"
        )

        cmd = build_docker_run_command(
            safe_repo, test_dir, test.contract_test_filename, cfg
        )
        executor = runner_fn or _default_docker_runner
        started = time.perf_counter()
        exit_code, raw_stdout, raw_stderr, timed_out = executor(
            cmd, cfg.sandbox_timeout_seconds
        )
        elapsed_ms = int((time.perf_counter() - started) * 1000)

    clean_stdout, _ = redact_secrets(raw_stdout)
    clean_stderr, _ = redact_secrets(raw_stderr)
    reproduced = exit_code == 0 and not timed_out
    resulting_status = "VERIFIED" if reproduced else "SUSPECTED"

    return SandboxExecutionResult(
        test_id=test.test_id,
        finding_id=test.finding_id,
        project_id=test.project_id,
        reproduced=reproduced,
        resulting_status=resulting_status,
        exit_code=exit_code,
        timed_out=timed_out,
        sandbox_image=cfg.sandbox_image,
        docker_flags=cmd,
        stdout=clean_stdout,
        stderr=clean_stderr,
        duration_ms=elapsed_ms,
    )


def execute_finding_in_zip_sandbox(
    zip_bytes: bytes,
    finding: CandidateFinding,
    *,
    settings: Settings | None = None,
    runner_fn: Callable[[list[str], int], tuple[int, str, str, bool]] | None = None,
) -> tuple[GeneratedRegressionTest, SandboxExecutionResult]:
    """Safely unpack a ZIP copy, generate a regression test, and run it in Docker sandbox."""
    cfg = settings or get_settings()
    cfg.workspace_root.mkdir(parents=True, exist_ok=True)
    test = generate_regression_test(finding)

    with tempfile.TemporaryDirectory(
        prefix="neuroaudit_zip_sandbox_", dir=cfg.workspace_root
    ) as tmpdir:
        safe_repo = Path(tmpdir) / "repo"
        safe_repo.mkdir(parents=True, exist_ok=True)
        _extract_safe_zip_copy(zip_bytes, safe_repo, cfg)
        result = run_test_in_sandbox(
            safe_repo, test, settings=cfg, runner_fn=runner_fn
        )
    return test, result
