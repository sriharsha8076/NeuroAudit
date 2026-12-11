"""FastAPI entrypoint for the NeuroAudit AI Engine."""

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile, status
from pydantic import BaseModel, Field

from config import Settings, get_settings
from ingestion.ingestor import (
    IngestionError,
    IngestionInventory,
    ingest_github_repo,
    ingest_zip_bytes,
)

app = FastAPI(
    title="NeuroAudit AI Engine",
    version="0.1.0",
    description="Semantic error detection, project intelligence, hybrid RAG, and sandbox verification.",
)


class HealthResponse(BaseModel):
    """Health check response schema."""

    status: str
    service: str
    version: str


class GitHubIngestRequest(BaseModel):
    """Payload for cloning and ingesting a GitHub repository."""

    repo_url: str = Field(..., min_length=1)
    branch: str | None = None
    project_id: str | None = None


@app.get("/health", response_model=HealthResponse)
def health(settings: Settings = Depends(get_settings)) -> HealthResponse:
    """Return service liveness metadata without exposing any configuration secrets."""
    return HealthResponse(
        status="ok",
        service="neuroaudit-ai-engine",
        version=settings.app_version,
    )


@app.post("/ingest/zip", response_model=IngestionInventory)
async def ingest_zip_endpoint(
    file: UploadFile = File(...),
    project_id: str | None = Form(default=None),
    settings: Settings = Depends(get_settings),
) -> IngestionInventory:
    """Ingest an uploaded ZIP archive inside an isolated temporary workspace."""
    filename = file.filename or "upload.zip"
    if not filename.lower().endswith(".zip"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file must be a .zip archive",
        )

    payload = await file.read()
    if len(payload) > settings.max_zip_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"ZIP archive exceeds max allowed size of {settings.max_zip_bytes} bytes",
        )

    try:
        return ingest_zip_bytes(
            payload,
            source_name=filename,
            project_id=project_id,
            settings=settings,
        )
    except IngestionError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@app.post("/ingest/github", response_model=IngestionInventory)
def ingest_github_endpoint(
    request: GitHubIngestRequest,
    settings: Settings = Depends(get_settings),
) -> IngestionInventory:
    """Shallow-clone a public GitHub repository into a temporary workspace and ingest it."""
    try:
        return ingest_github_repo(
            request.repo_url,
            branch=request.branch,
            project_id=request.project_id,
            settings=settings,
        )
    except IngestionError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
