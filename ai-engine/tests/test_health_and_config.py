"""Tests for FastAPI /health endpoint and environment settings."""

from fastapi.testclient import TestClient

from config import Settings
from main import app


def test_health_endpoint_returns_ok_without_leaking_secrets(monkeypatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaSySecretKeyThatMustNeverAppearInHealth123")
    client = TestClient(app)

    response = client.get("/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["service"] == "neuroaudit-ai-engine"
    assert "AIzaSySecretKeyThatMustNeverAppearInHealth123" not in response.text


def test_settings_reads_env_and_hides_secret_str(monkeypatch) -> None:
    monkeypatch.setenv("AI_ENGINE_PORT", "8099")
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaSyTestEnvSecret1234567890123456")

    settings = Settings()
    assert settings.ai_engine_port == 8099
    assert settings.gemini_api_key.get_secret_value() == "AIzaSyTestEnvSecret1234567890123456"
    assert "AIzaSyTestEnvSecret" not in repr(settings)
