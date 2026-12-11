"""FastAPI entrypoint for the NeuroAudit AI Engine."""

from functools import lru_cache

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile, status
from pydantic import BaseModel, Field

from agents import (
    EvidenceBoundError,
    InvestigationAgent,
    LLMClient,
    ValidatedDiagnosis,
    get_llm_client,
)
from config import Settings, get_settings
from detection import CandidateFinding, DetectionResult, run_deterministic_detection
from ingestion.ingestor import (
    IngestionError,
    IngestionInventory,
    ingest_github_repo,
    ingest_zip_bytes,
)
from project_intelligence import ProjectModel, extract_project_model
from retrieval import HybridRetriever, RagQueryResponse, RetrievalFilters
from test_generation import (
    GeneratedRegressionTest,
    SandboxExecutionResult,
    execute_finding_in_zip_sandbox,
    generate_regression_test,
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


class RagIndexResponse(BaseModel):
    """Summary returned after indexing a project into Qdrant and BM25."""

    project_id: str
    chunks_indexed: int
    services: list[str]


class RagQueryRequest(BaseModel):
    """Query payload for hybrid RRF RAG search."""

    project_id: str = Field(..., min_length=1)
    query: str = Field(..., min_length=1)
    top_k: int = Field(default=5, ge=1, le=50)
    filters: RetrievalFilters | None = None


class InvestigateRequest(BaseModel):
    """Payload to investigate a deterministic CANDIDATE finding with Gemini + RAG."""

    project_id: str = Field(..., min_length=1)
    finding: CandidateFinding


class GenerateTestRequest(BaseModel):
    """Payload to generate a regression test for a CandidateFinding."""

    finding: CandidateFinding
    project_model: ProjectModel | None = None


class SandboxExecuteResponse(BaseModel):
    """Combined generated regression test and sandbox execution verdict."""

    test: GeneratedRegressionTest
    execution: SandboxExecutionResult


def get_llm_dependency(settings: Settings = Depends(get_settings)) -> LLMClient:
    """Resolve configured Gemini client or raise HTTP 503 if API key is missing."""
    try:
        return get_llm_client(settings)
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc


@lru_cache(maxsize=1)
def get_hybrid_retriever() -> HybridRetriever:
    """Return shared HybridRetriever instance configured from environment settings."""
    return HybridRetriever(settings=get_settings())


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


@app.post("/project-model/zip", response_model=ProjectModel)
async def project_model_from_zip(
    file: UploadFile = File(...),
    project_id: str | None = Form(default=None),
    settings: Settings = Depends(get_settings),
) -> ProjectModel:
    """Ingest a ZIP repository and extract its Project Intelligence model."""
    inventory = await ingest_zip_endpoint(file=file, project_id=project_id, settings=settings)
    return extract_project_model(inventory)


@app.post("/project-model/github", response_model=ProjectModel)
def project_model_from_github(
    request: GitHubIngestRequest,
    settings: Settings = Depends(get_settings),
) -> ProjectModel:
    """Clone a GitHub repository and extract its Project Intelligence model."""
    inventory = ingest_github_endpoint(request=request, settings=settings)
    return extract_project_model(inventory)


@app.post("/detect/project-model", response_model=DetectionResult)
def detect_from_project_model(model: ProjectModel) -> DetectionResult:
    """Run deterministic semantic detectors on an extracted ProjectModel."""
    return run_deterministic_detection(model)


@app.post("/detect/zip", response_model=DetectionResult)
async def detect_from_zip(
    file: UploadFile = File(...),
    project_id: str | None = Form(default=None),
    settings: Settings = Depends(get_settings),
) -> DetectionResult:
    """Ingest a ZIP repository, build its ProjectModel, and detect semantic mismatches."""
    model = await project_model_from_zip(file=file, project_id=project_id, settings=settings)
    return run_deterministic_detection(model)


@app.post("/detect/github", response_model=DetectionResult)
def detect_from_github(
    request: GitHubIngestRequest,
    settings: Settings = Depends(get_settings),
) -> DetectionResult:
    """Clone a GitHub repository, build its ProjectModel, and detect semantic mismatches."""
    model = project_model_from_github(request=request, settings=settings)
    return run_deterministic_detection(model)


@app.post("/rag/index/zip", response_model=RagIndexResponse)
async def rag_index_from_zip(
    file: UploadFile = File(...),
    project_id: str = Form(...),
    settings: Settings = Depends(get_settings),
    retriever: HybridRetriever = Depends(get_hybrid_retriever),
) -> RagIndexResponse:
    """Ingest a ZIP archive, extract ProjectModel, and index chunks per project."""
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
        inventory = ingest_zip_bytes(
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

    model = extract_project_model(inventory)
    chunks = retriever.index_project(project_id, inventory, project_model=model)
    return RagIndexResponse(
        project_id=project_id,
        chunks_indexed=len(chunks),
        services=[s.name for s in model.services],
    )


@app.post("/rag/query", response_model=RagQueryResponse)
def rag_query_endpoint(
    request: RagQueryRequest,
    retriever: HybridRetriever = Depends(get_hybrid_retriever),
) -> RagQueryResponse:
    """Run hybrid Qdrant + BM25 RRF retrieval strictly scoped to project_id."""
    results = retriever.search(
        request.project_id,
        request.query,
        top_k=request.top_k,
        filters=request.filters,
    )
    return RagQueryResponse(
        project_id=request.project_id,
        query=request.query,
        filters=request.filters or RetrievalFilters(),
        results=results,
    )


@app.post("/investigate", response_model=ValidatedDiagnosis)
def investigate_finding_endpoint(
    request: InvestigateRequest,
    retriever: HybridRetriever = Depends(get_hybrid_retriever),
    llm_client: LLMClient = Depends(get_llm_dependency),
) -> ValidatedDiagnosis:
    """Investigate a finding via query rewrite -> hybrid RAG -> Gemini -> citation guard."""
    agent = InvestigationAgent(retriever=retriever, llm_client=llm_client)
    try:
        return agent.investigate(request.finding, project_id=request.project_id)
    except EvidenceBoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc


@app.post("/tests/generate", response_model=GeneratedRegressionTest)
def generate_test_endpoint(request: GenerateTestRequest) -> GeneratedRegressionTest:
    """Generate JUnit 5 + sandbox contract regression tests for a finding."""
    return generate_regression_test(request.finding, project_model=request.project_model)


@app.post("/tests/execute-zip", response_model=SandboxExecuteResponse)
async def execute_test_zip_endpoint(
    file: UploadFile = File(...),
    finding_json: str = Form(...),
    settings: Settings = Depends(get_settings),
) -> SandboxExecuteResponse:
    """Run generated verification test against a read-only ZIP copy inside Docker sandbox."""
    filename = file.filename or "upload.zip"
    if not filename.lower().endswith(".zip"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file must be a .zip archive",
        )
    try:
        finding = CandidateFinding.model_validate_json(finding_json)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid finding_json: {exc}",
        ) from exc

    payload = await file.read()
    try:
        test, execution = execute_finding_in_zip_sandbox(
            payload, finding, settings=settings
        )
    except IngestionError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    return SandboxExecuteResponse(test=test, execution=execution)
