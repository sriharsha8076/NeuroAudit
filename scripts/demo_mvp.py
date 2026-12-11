#!/usr/bin/env python3
"""End-to-end MVP verification script for the NeuroAudit ChargeSphere demo."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

REPO_ROOT = Path(__file__).resolve().parents[1]


def _http_json(
    url: str,
    *,
    method: str = "GET",
    payload: dict | None = None,
    token: str | None = None,
    timeout: int = 30,
) -> tuple[int, dict | list]:
    headers = {"Accept": "application/json"}
    data: bytes | None = None
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode("utf-8")

    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {exc.code} {method} {url}: {body}") from exc


def _upload_multipart_zip(
    url: str,
    zip_bytes: bytes,
    filename: str,
    project_name: str,
    token: str,
) -> dict:
    boundary = f"----NeuroAuditBoundary{uuid.uuid4().hex}"
    parts = [
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="name"\r\n\r\n'
        f"{project_name}\r\n".encode("utf-8"),
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="description"\r\n\r\n'
        f"ChargeSphere Wh vs kWh semantic mismatch demo\r\n".encode("utf-8"),
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        f"Content-Type: application/zip\r\n\r\n".encode("utf-8"),
        zip_bytes,
        f"\r\n--{boundary}--\r\n".encode("utf-8"),
    ]
    body = b"".join(parts)
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": f"multipart/form-data; boundary={boundary}",
        "Accept": "application/json",
    }
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        err = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"ZIP upload failed ({exc.code}): {err}") from exc


def _build_bug_zip(explicit_zip: Path | None, git_ref: str | None) -> bytes:
    if explicit_zip is not None:
        return explicit_zip.read_bytes()

    refs = [git_ref] if git_ref else ["bug/unit-mismatch", "origin/bug/unit-mismatch"]
    for ref in refs:
        proc = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "archive", "--format=zip", f"{ref}:demo/chargesphere"],
            capture_output=True,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout:
            return proc.stdout

    raise RuntimeError(
        "Unable to export demo/chargesphere from git ref 'bug/unit-mismatch' or "
        "'origin/bug/unit-mismatch'. Pass --zip <path> explicitly."
    )


def _wait_for_platform(base_url: str, timeout_seconds: int) -> None:
    frontend_root = base_url[:-4] if base_url.endswith("/api") else base_url
    deadline = time.monotonic() + timeout_seconds
    last_err = ""
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"{frontend_root}/", timeout=5) as resp:
                if resp.status == 200:
                    # Also verify API gateway reaches neuroaudit-api.
                    req = urllib.request.Request(f"{base_url}/projects", method="GET")
                    try:
                        urllib.request.urlopen(req, timeout=5)
                    except urllib.error.HTTPError as exc:
                        if exc.code in {401, 403}:
                            return
        except Exception as exc:
            last_err = str(exc)
        time.sleep(2)
    raise RuntimeError(f"NeuroAudit platform did not become ready within {timeout_seconds}s: {last_err}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run NeuroAudit MVP end-to-end demo.")
    parser.add_argument(
        "--base-url",
        default="http://localhost:5173/api",
        help="Base API URL (default: http://localhost:5173/api)",
    )
    parser.add_argument("--zip", type=Path, default=None, help="Optional pre-built ChargeSphere ZIP path")
    parser.add_argument("--ref", default=None, help="Optional git branch/tag containing demo/chargesphere")
    parser.add_argument("--timeout", type=int, default=120, help="Readiness and analysis timeout seconds")
    args = parser.parse_args()

    base_url = args.base_url.rstrip("/")
    print(f"[1/8] Waiting for NeuroAudit at {base_url} ...")
    _wait_for_platform(base_url, args.timeout)

    zip_bytes = _build_bug_zip(args.zip, args.ref)
    suffix = uuid.uuid4().hex[:8]
    username = f"demo_{suffix}"
    email = f"{username}@neuroaudit.dev"
    password = "DemoPassword123!"

    print(f"[2/8] Registering demo user {username} ...")
    _, auth = _http_json(
        f"{base_url}/auth/register",
        method="POST",
        payload={"username": username, "email": email, "password": password},
    )
    token = auth["accessToken"]

    print("[3/8] Uploading ChargeSphere bug/unit-mismatch ZIP ...")
    project = _upload_multipart_zip(
        f"{base_url}/projects/upload",
        zip_bytes,
        "chargesphere-bug.zip",
        f"ChargeSphere MVP Demo ({suffix})",
        token,
    )
    project_id = project["id"]
    print(f"      Project created: {project_id}")

    print("[4/8] Triggering async semantic analysis ...")
    _, started = _http_json(f"{base_url}/projects/{project_id}/analyze", method="POST", token=token)
    print(f"      Job queued: {started['jobId']} ({started['jobStatus']})")

    deadline = time.monotonic() + args.timeout
    status_data: dict = started
    while time.monotonic() < deadline:
        _, status_data = _http_json(f"{base_url}/projects/{project_id}/status", token=token)
        if status_data["jobStatus"] in {"COMPLETED", "FAILED"}:
            break
        time.sleep(1.0)

    if status_data["jobStatus"] != "COMPLETED":
        raise RuntimeError(f"Analysis did not complete cleanly: {status_data}")

    print(
        f"[5/8] Analysis COMPLETED: services={status_data['totalServices']}, "
        f"findings={status_data['totalFindings']}"
    )
    if status_data.get("warnings"):
        print(f"      Warnings: {'; '.join(status_data['warnings'])}")

    _, services_data = _http_json(f"{base_url}/projects/{project_id}/services", token=token)
    service_names = [s["name"] for s in services_data["services"]]
    print(f"      Services: {', '.join(service_names)}")

    _, findings = _http_json(f"{base_url}/projects/{project_id}/findings", token=token)
    if not findings:
        raise RuntimeError("Expected at least one semantic finding, got 0")
    finding = findings[0]
    finding_id = finding["id"]
    print(
        f"[6/8] Finding {finding_id}: {finding['severity']} {finding['status']} "
        f"({finding['producerUnit']} -> {finding['consumerUnit']} on {finding['eventName']}.{finding['fieldName']})"
    )

    _, detail = _http_json(f"{base_url}/findings/{finding_id}", token=token)
    first_ev = detail["evidence"][0]
    encoded_path = urllib.parse.quote(first_ev["filePath"], safe="")
    _, file_content = _http_json(
        f"{base_url}/projects/{project_id}/file-content?path={encoded_path}",
        token=token,
    )
    print(
        f"      Evidence preview: {file_content['filePath']} "
        f"(available={file_content['available']}, lines={file_content['totalLines']}, "
        f"span=L{first_ev['lineStart']}-L{first_ev['lineEnd']})"
    )

    print("[7/8] Generating regression test ...")
    _, gen_test = _http_json(
        f"{base_url}/findings/{finding_id}/generate-test",
        method="POST",
        token=token,
    )
    test_id = gen_test["id"]
    print(f"      Generated {gen_test['junitFilename']} and {gen_test['contractTestFilename']}")

    print("[8/8] Executing test in isolated Docker sandbox ...")
    _, exec_res = _http_json(
        f"{base_url}/tests/{test_id}/execute",
        method="POST",
        token=token,
        timeout=90,
    )
    print(
        f"      Sandbox verdict: reproduced={exec_res['reproduced']}, "
        f"findingStatus={exec_res['findingStatus']}, exitCode={exec_res['exitCode']}"
    )
    if exec_res["findingStatus"] != "VERIFIED" or not exec_res["reproduced"]:
        raise RuntimeError(f"Expected VERIFIED finding after sandbox run, got: {exec_res}")

    _, report = _http_json(f"{base_url}/projects/{project_id}/report", token=token)
    print(
        f"\nSUCCESS: Dashboard report confirms verifiedFindings={report['summary']['verifiedFindings']} "
        f"/ totalFindings={report['summary']['totalFindings']}"
    )
    print(f"Login in UI at http://localhost:5173 with username='{username}' password='{password}'")
    return 0


if __name__ == "__main__":
    sys.exit(main())
