"""Environment-backed configuration for the NeuroAudit AI Engine."""

from functools import lru_cache
from pathlib import Path
import tempfile

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "NeuroAudit AI Engine"
    app_version: str = "0.1.0"
    ai_engine_host: str = Field(default="0.0.0.0", alias="AI_ENGINE_HOST")
    ai_engine_port: int = Field(default=8000, alias="AI_ENGINE_PORT")

    gemini_api_key: SecretStr = Field(default=SecretStr(""), alias="GEMINI_API_KEY")
    gemini_model: str = Field(default="gemini-2.5-flash", alias="GEMINI_MODEL")

    qdrant_host: str = Field(default="localhost", alias="QDRANT_HOST")
    qdrant_port: int = Field(default=6333, alias="QDRANT_PORT")
    qdrant_location: str = Field(default=":memory:", alias="QDRANT_LOCATION")
    embedding_model: str = Field(default="BAAI/bge-m3", alias="EMBEDDING_MODEL")
    embedding_backend: str = Field(default="auto", alias="EMBEDDING_BACKEND")
    reranker_model: str = Field(default="BAAI/bge-reranker-base", alias="RERANKER_MODEL")
    reranker_backend: str = Field(default="auto", alias="RERANKER_BACKEND")
    neo4j_uri: str = Field(default="bolt://localhost:7687", alias="NEO4J_URI")
    neo4j_user: str = Field(default="neo4j", alias="NEO4J_USER")
    neo4j_password: str = Field(default="changeme_neo4j_password", alias="NEO4J_PASSWORD")
    neo4j_backend: str = Field(default="auto", alias="NEO4J_BACKEND")

    workspace_root: Path = Field(
        default_factory=lambda: Path(tempfile.gettempdir()) / "neuroaudit_workspaces",
        alias="AI_ENGINE_WORKSPACE_ROOT",
    )
    max_zip_bytes: int = Field(default=50 * 1024 * 1024, alias="MAX_ZIP_BYTES")
    max_uncompressed_bytes: int = Field(
        default=200 * 1024 * 1024, alias="MAX_UNCOMPRESSED_BYTES"
    )
    max_files: int = Field(default=5000, alias="MAX_INGEST_FILES")
    max_file_bytes: int = Field(default=2 * 1024 * 1024, alias="MAX_FILE_BYTES")
    git_clone_timeout_seconds: int = Field(
        default=60, alias="GIT_CLONE_TIMEOUT_SECONDS"
    )
    sandbox_image: str = Field(default="neuroaudit-sandbox:latest", alias="SANDBOX_IMAGE")
    sandbox_timeout_seconds: int = Field(default=60, alias="SANDBOX_TIMEOUT_SECONDS")
    sandbox_memory_limit: str = Field(default="512m", alias="SANDBOX_MEMORY_LIMIT")
    sandbox_cpu_limit: str = Field(default="1.0", alias="SANDBOX_CPU_LIMIT")
    sandbox_host_workspace_root: str = Field(default="", alias="SANDBOX_HOST_WORKSPACE_ROOT")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
