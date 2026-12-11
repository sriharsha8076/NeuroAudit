"""Tests for repository ingestion (directory, ZIP, GitHub) and secret protection."""

import io
from pathlib import Path
import shutil
import zipfile

from fastapi.testclient import TestClient
import pytest

from ingestion.ingestor import IngestionError, ingest_directory, ingest_zip_bytes
from main import app

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_CHARGESPHERE = REPO_ROOT / "demo" / "chargesphere"


def _zip_directory(root: Path) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(root.rglob("*")):
            if path.is_file():
                zf.write(path, path.relative_to(root).as_posix())
    return buf.getvalue()


def test_ingest_demo_chargesphere_directory_returns_complete_inventory() -> None:
    inventory = ingest_directory(DEMO_CHARGESPHERE, source_ref="demo/chargesphere")

    paths = {entry.path for entry in inventory.files}
    assert "pom.xml" in paths
    assert "charging-service/pom.xml" in paths
    assert "billing-service/pom.xml" in paths
    assert (
        "charging-service/src/main/java/com/chargesphere/charging/kafka/ChargingEventProducer.java"
        in paths
    )
    assert (
        "billing-service/src/main/java/com/chargesphere/billing/kafka/EnergyConsumedListener.java"
        in paths
    )
    assert "charging-service/src/main/resources/application.yml" in paths
    assert "billing-service/src/main/resources/application.yml" in paths
    assert "README.md" in paths

    # Ensure build/wrapper dirs never enter included files
    assert not any(p.startswith("charging-service/target/") for p in paths)
    assert not any(p.startswith("billing-service/target/") for p in paths)
    assert not any(p.startswith(".mvn/") for p in paths)


def test_ingest_zip_excludes_secret_files_and_redacts_inline_secrets(tmp_path: Path) -> None:
    repo = tmp_path / "sample-repo"
    (repo / "src" / "main" / "resources").mkdir(parents=True)
    (repo / ".git").mkdir()
    (repo / "target" / "classes").mkdir(parents=True)

    env_secret = "GEMINI_API_KEY=AIzaSySuperSecretGeminiKey1234567890"
    rsa_secret = "-----BEGIN RSA PRIVATE KEY-----\nMIIEowIBAAKCAQEA12345\n-----END RSA PRIVATE KEY-----"
    inline_pwd = "MyTopSecretDbPassword99"
    inline_gh = "ghp_1234567890abcdefghij1234567890abcd"

    (repo / ".env").write_text(env_secret, encoding="utf-8")
    (repo / ".env.local").write_text("DB_PASS=secret12345\n", encoding="utf-8")
    (repo / "id_rsa").write_text(rsa_secret, encoding="utf-8")
    (repo / "service-key.pem").write_text(rsa_secret, encoding="utf-8")
    (repo / "secrets.yml").write_text("jwt_secret: abcdefgh123456\n", encoding="utf-8")
    (repo / ".git" / "config").write_text("[core]\n\trepositoryformatversion = 0\n", encoding="utf-8")
    (repo / "target" / "classes" / "App.class").write_bytes(b"\xca\xfe\xba\xbe")
    (repo / "src" / "main" / "resources" / "application.yml").write_text(
        f"spring:\n  datasource:\n    password: {inline_pwd}\n    safe_ref: ${{DB_PASSWORD:changeme}}\n"
        f"github:\n  token: {inline_gh}\n",
        encoding="utf-8",
    )

    zip_bytes = _zip_directory(repo)
    client = TestClient(app)
    resp = client.post(
        "/ingest/zip",
        files={"file": ("sample-repo.zip", zip_bytes, "application/zip")},
        data={"project_id": "proj-sec-1"},
    )
    assert resp.status_code == 200
    body = resp.text

    # Zero raw secrets leaked anywhere in API response
    for leaked in (env_secret, "AIzaSySuperSecretGeminiKey", "MIIEowIBAAKCAQEA12345", inline_pwd, inline_gh, "secret12345"):
        assert leaked not in body

    data = resp.json()
    assert data["project_id"] == "proj-sec-1"
    assert data["redactions_applied"] >= 2
    assert data["excluded_by_reason"]["secret_file"] >= 5
    assert data["excluded_by_reason"]["git_metadata"] >= 1
    assert data["excluded_by_reason"]["build_artifact"] >= 1
    included_paths = {f["path"] for f in data["files"]}
    assert included_paths == {"src/main/resources/application.yml"}

    # Spring placeholder (${DB_PASSWORD:changeme}) must remain intact
    assert data["files"][0]["parsed"]["parse_error"] is None
    yml_entries = data["files"][0]["parsed"]["data"]["entries"]
    by_key = {e["key_path"]: e["value"] for e in yml_entries}
    assert by_key["spring.datasource.password"] == "REDACTED_SECRET"
    assert by_key["spring.datasource.safe_ref"] == "${DB_PASSWORD:changeme}"


def test_ingest_zip_rejects_zip_slip_and_symlinks() -> None:
    # Zip Slip attempt
    slip_buf = io.BytesIO()
    with zipfile.ZipFile(slip_buf, "w") as zf:
        zf.writestr("../../etc/passwd", "root:x:0:0")

    with pytest.raises(IngestionError, match="Path traversal"):
        ingest_zip_bytes(slip_buf.getvalue())

    # Symlink entry attempt
    sym_buf = io.BytesIO()
    with zipfile.ZipFile(sym_buf, "w") as zf:
        info = zipfile.ZipInfo("evil_link")
        info.create_system = 3
        info.external_attr = (0o120777 << 16)
        zf.writestr(info, "/etc/passwd")

    with pytest.raises(IngestionError, match="Symlink"):
        ingest_zip_bytes(sym_buf.getvalue())


def test_ingest_zip_endpoint_rejects_non_zip() -> None:
    client = TestClient(app)
    resp = client.post(
        "/ingest/zip",
        files={"file": ("not-a-zip.txt", b"hello", "text/plain")},
    )
    assert resp.status_code == 400


def test_ingest_github_endpoint_validates_url_and_strips_git(monkeypatch) -> None:
    client = TestClient(app)

    bad = client.post("/ingest/github", json={"repo_url": "file:///etc/passwd"})
    assert bad.status_code == 400

    bad_branch = client.post(
        "/ingest/github",
        json={"repo_url": "https://github.com/org/repo", "branch": "--upload-pack=evil"},
    )
    assert bad_branch.status_code == 400

    def fake_clone(repo_url: str, dest_dir: Path, branch: str | None, timeout: int) -> None:
        assert repo_url == "https://github.com/sriharsha8076/NeuroAudit.git"
        assert branch == "main"
        shutil.copytree(DEMO_CHARGESPHERE, dest_dir)
        (dest_dir / ".git").mkdir(exist_ok=True)
        (dest_dir / ".git" / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")

    monkeypatch.setattr("ingestion.ingestor._default_git_clone", fake_clone)
    resp = client.post(
        "/ingest/github",
        json={
            "repo_url": "https://github.com/sriharsha8076/NeuroAudit",
            "branch": "main",
            "project_id": "proj-gh-1",
        },
    )
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["source_type"] == "github"
    assert payload["excluded_by_reason"].get("git_metadata", 0) >= 1
    assert any(f["path"] == "pom.xml" for f in payload["files"])
