"""Tests for regression test generation and hardened Docker sandbox verification (S09)."""

import io
import json
from pathlib import Path
import subprocess
import zipfile

from fastapi.testclient import TestClient

from config import Settings
from detection import run_deterministic_detection
from ingestion.ingestor import ingest_zip_bytes
from main import app
from project_intelligence import extract_project_model
from test_generation import (
    generate_regression_test,
    run_test_in_sandbox,
)
from test_generation.sandbox import build_docker_run_command

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_CHARGESPHERE = REPO_ROOT / "demo" / "chargesphere"


def _archive_subdir(ref_spec: str) -> bytes:
    proc = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "archive", "--format=zip", ref_spec],
        capture_output=True,
        check=True,
    )
    return proc.stdout


def _zip_dir_excluding_target(root: Path) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(root.rglob("*")):
            rel = path.relative_to(root)
            if any(part in {"target", ".mvn", ".git"} for part in rel.parts):
                continue
            if path.is_file():
                zf.write(path, rel.as_posix())
    return buf.getvalue()


def test_generated_regression_test_contains_junit_and_contract_code() -> None:
    bug_zip = _archive_subdir("bug/unit-mismatch:demo/chargesphere")
    inv = ingest_zip_bytes(bug_zip, project_id="gen-test-1")
    model = extract_project_model(inv)
    finding = run_deterministic_detection(model).findings[0]

    client = TestClient(app)
    resp = client.post("/tests/generate", json={"finding": finding.model_dump()})
    assert resp.status_code == 200
    data = resp.json()
    assert data["junit_filename"] == "UnitMismatchRegressionTest.java"
    assert "@Test" in data["junit_code"]
    assert "BillingService" in data["junit_code"]
    assert '"Wh"' in data["junit_code"]
    assert data["contract_test_filename"] == "test_unit_mismatch_contract.py"
    assert "NEUROAUDIT_SANDBOX_RESULT=" in data["contract_test_code"]
    assert len(data["citations"]) >= 2


def test_sandbox_flags_enforce_network_none_limits_and_readonly_mounts(tmp_path: Path) -> None:
    bug_zip = _archive_subdir("bug/unit-mismatch:demo/chargesphere")
    finding = run_deterministic_detection(
        extract_project_model(ingest_zip_bytes(bug_zip, project_id="flags-test"))
    ).findings[0]
    gen_test = generate_regression_test(finding)

    repo = tmp_path / "repo"
    (repo / "charging-service").mkdir(parents=True)
    (repo / "charging-service" / "Main.java").write_text("class Main {}", encoding="utf-8")
    (repo / ".env").write_text("GEMINI_API_KEY=AIzaSySecretThatMustNotMount123456", encoding="utf-8")

    observed: dict = {}

    def fake_runner(cmd: list[str], timeout_seconds: int) -> tuple[int, str, str, bool]:
        observed["cmd"] = cmd
        observed["timeout"] = timeout_seconds
        repo_mount = next(arg for arg in cmd if arg.endswith(":/workspace/repo:ro"))
        mounted_host_dir = Path(repo_mount.split(":/workspace/repo:ro")[0])
        observed["env_copied_into_mount"] = (mounted_host_dir / ".env").exists()
        return 0, "ok GEMINI_API_KEY=AIzaSySecretLeakTest1234567890", "", False

    cfg = Settings(SANDBOX_TIMEOUT_SECONDS=45, SANDBOX_MEMORY_LIMIT="512m", SANDBOX_CPU_LIMIT="1.0")
    result = run_test_in_sandbox(repo, gen_test, settings=cfg, runner_fn=fake_runner)

    cmd = observed["cmd"]
    assert cmd[:4] == ["docker", "run", "--rm", "--network=none"]
    assert "--read-only" in cmd
    assert "--cpus" in cmd and "1.0" in cmd
    assert "--memory" in cmd and "512m" in cmd
    assert "--pids-limit" in cmd and "128" in cmd
    assert "--cap-drop=ALL" in cmd
    assert "--security-opt=no-new-privileges:true" in cmd
    assert any(arg.endswith(":/workspace/repo:ro") for arg in cmd)
    assert any(arg.endswith(":/workspace/tests:ro") for arg in cmd)
    assert observed["timeout"] == 45
    assert observed["env_copied_into_mount"] is False
    assert "AIzaSySecretLeakTest" not in result.stdout
    assert result.reproduced is True
    assert result.resulting_status == "VERIFIED"


def test_sandbox_timeout_and_failure_yield_suspected_status(tmp_path: Path) -> None:
    bug_zip = _archive_subdir("bug/unit-mismatch:demo/chargesphere")
    finding = run_deterministic_detection(
        extract_project_model(ingest_zip_bytes(bug_zip, project_id="timeout-test"))
    ).findings[0]
    gen_test = generate_regression_test(finding)

    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "Dummy.java").write_text("class Dummy {}", encoding="utf-8")

    def timeout_runner(cmd: list[str], timeout_seconds: int):
        return 124, "", f"Timed out after {timeout_seconds}s", True

    res_timeout = run_test_in_sandbox(repo, gen_test, runner_fn=timeout_runner)
    assert res_timeout.timed_out is True
    assert res_timeout.reproduced is False
    assert res_timeout.resulting_status == "SUSPECTED"

    def fail_runner(cmd: list[str], timeout_seconds: int):
        return 1, "Not reproduced", "", False

    res_fail = run_test_in_sandbox(repo, gen_test, runner_fn=fail_runner)
    assert res_fail.reproduced is False
    assert res_fail.resulting_status == "SUSPECTED"


def test_live_docker_sandbox_verifies_bug_branch_and_suspects_fixed_copy(tmp_path: Path) -> None:
    # Confirm Docker daemon and sandbox image are reachable (tests run inside --network=none container).
    ping = subprocess.run(["docker", "image", "inspect", "neuroaudit-sandbox:latest"], capture_output=True)
    assert ping.returncode == 0, "Docker daemon or neuroaudit-sandbox:latest image unavailable"

    client = TestClient(app)

    # 1. Bug branch -> deterministic detection fires, live Docker sandbox reproduces -> VERIFIED
    bug_zip = _archive_subdir("bug/unit-mismatch:demo/chargesphere")
    detect_bug = client.post(
        "/detect/zip",
        files={"file": ("chargesphere-bug.zip", bug_zip, "application/zip")},
        data={"project_id": "live-bug"},
    )
    assert detect_bug.status_code == 200
    findings = detect_bug.json()["findings"]
    assert len(findings) == 1
    finding = findings[0]

    exec_resp = client.post(
        "/tests/execute-zip",
        files={"file": ("chargesphere-bug.zip", bug_zip, "application/zip")},
        data={"finding_json": json.dumps(finding)},
    )
    assert exec_resp.status_code == 200
    exec_data = exec_resp.json()["execution"]
    assert exec_data["exit_code"] == 0
    assert exec_data["reproduced"] is True
    assert exec_data["resulting_status"] == "VERIFIED"
    assert "--network=none" in exec_data["docker_flags"]
    assert "--read-only" in exec_data["docker_flags"]
    assert '"reproduced": true' in exec_data["stdout"]
    assert '"actual_bill": 7500.0' in exec_data["stdout"]
    assert '"expected_bill": 7.5' in exec_data["stdout"]

    # 2. Patched consumer (converts Wh -> kWh) -> sandbox does NOT reproduce -> SUSPECTED
    patched_root = tmp_path / "patched"
    with zipfile.ZipFile(io.BytesIO(bug_zip), "r") as zf:
        zf.extractall(patched_root)
    billing_svc = (
        patched_root
        / "billing-service/src/main/java/com/chargesphere/billing/service/BillingService.java"
    )
    orig_src = billing_svc.read_text(encoding="utf-8")
    patched_src = orig_src.replace(
        "BigDecimal energyKwh = event.getEnergy();",
        'BigDecimal energyKwh = "Wh".equalsIgnoreCase(event.getUnit()) ? event.getEnergy().divide(new BigDecimal("1000")) : event.getEnergy();',
    )
    billing_svc.write_text(patched_src, encoding="utf-8")
    patched_zip = _zip_dir_excluding_target(patched_root)

    patched_resp = client.post(
        "/tests/execute-zip",
        files={"file": ("chargesphere-patched.zip", patched_zip, "application/zip")},
        data={"finding_json": json.dumps(finding)},
    )
    assert patched_resp.status_code == 200
    patched_exec = patched_resp.json()["execution"]
    assert patched_exec["reproduced"] is False
    assert patched_exec["resulting_status"] == "SUSPECTED"
    assert '"reproduced": false' in patched_exec["stdout"]
    assert '"actual_bill": 7.5' in patched_exec["stdout"]

    # 3. Correct version (main) -> no finding emitted
    main_zip = _archive_subdir("main:demo/chargesphere")
    detect_ok = client.post(
        "/detect/zip",
        files={"file": ("chargesphere-main.zip", main_zip, "application/zip")},
        data={"project_id": "live-ok"},
    )
    assert detect_ok.status_code == 200
    assert detect_ok.json()["findings"] == []


def test_sandbox_host_mount_path_translation_for_containerized_ai_engine(tmp_path: Path) -> None:
    ws_root = tmp_path / "workspaces"
    repo_dir = ws_root / "run_1" / "repo"
    test_dir = ws_root / "run_1" / "tests"
    repo_dir.mkdir(parents=True)
    test_dir.mkdir(parents=True)

    settings = Settings(
        AI_ENGINE_WORKSPACE_ROOT=ws_root,
        SANDBOX_HOST_WORKSPACE_ROOT="/host/neuroaudit/workspaces",
    )
    cmd = build_docker_run_command(
        repo_dir, test_dir, "test_unit_mismatch_contract.py", settings
    )
    assert "/host/neuroaudit/workspaces/run_1/repo:/workspace/repo:ro" in cmd
    assert "/host/neuroaudit/workspaces/run_1/tests:/workspace/tests:ro" in cmd
