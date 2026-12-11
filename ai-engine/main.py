"""FastAPI entrypoint for the NeuroAudit AI Engine."""

from functools import lru_cache
from typing import Callable

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile, status
from pydantic import BaseModel, Field

from agents import (
    EvidenceBoundError,
    InvestigationAgent,
    LLMClient,
    LangGraphInvestigationWorkflow,
    ValidatedDiagnosis,
    WorkflowInvestigationResult,
    get_llm_client,
)
from config import Settings, get_settings
from detection import CandidateFinding, DetectionResult, run_deterministic_detection
from graph import (
    GraphBuildResponse,
    GraphImpactRequest,
    ImpactAnalysisResponse,
    KnowledgeGraphStore,
    ProjectKnowledgeGraph,
    build_knowledge_graph,
)
from ingestion.ingestor import (
    IngestionError,
    IngestionInventory,
    ingest_github_repo,
    ingest_zip_bytes,
)
from project_intelligence import ProjectModel, extract_project_model
from retrieval import (
    HistoricalIncident,
    HybridRetriever,
    PipelineKind,
    QueryRewriteResult,
    RagPipelineRouter,
    RagQueryResponse,
    RagQueryRewriter,
    Reranker,
    RetrievalFilters,
    RouteDecision,
    get_reranker,
)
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
    """Query payload for hybrid RRF, 5-pipeline routed, reranked, and compressed RAG search."""

    project_id: str = Field(..., min_length=1)
    query: str = Field(..., min_length=1)
    top_k: int = Field(default=5, ge=1, le=50)
    filters: RetrievalFilters | None = None
    expand_graph: bool = False
    use_router: bool = True
    finding_category: str | None = None
    rewrite: bool = False
    rerank: bool = False
    compress: bool = False


class AdvancedRagQueryRequest(BaseModel):
    """Query payload executing full S16 pipeline (rewrite -> route -> rerank -> compress)."""

    project_id: str = Field(..., min_length=1)
    query: str = Field(..., min_length=1)
    top_k: int = Field(default=5, ge=1, le=50)
    candidate_k: int = Field(default=12, ge=1, le=50)
    filters: RetrievalFilters | None = None
    expand_graph: bool = True
    use_router: bool = True
    finding_category: str | None = None
    rewrite: bool = True
    rerank: bool = True
    compress: bool = True


class QueryRewriteRequest(BaseModel):
    """Payload to inspect S16 query rewriting."""

    query: str = Field(..., min_length=1)
    service: str | None = None
    event: str | None = None
    field: str | None = None


class RouteQueryRequest(BaseModel):
    """Payload to inspect 5-pipeline query routing without executing search."""

    query: str = Field(..., min_length=1)
    explicit_pipeline: PipelineKind | None = None
    finding_category: str | None = None


class IncidentIndexRequest(BaseModel):
    """Payload to index historical incidents/fixes into the `historical` pipeline."""

    project_id: str = Field(..., min_length=1)
    incidents: list[HistoricalIncident]


class IncidentIndexResponse(BaseModel):
    """Summary returned after indexing historical incidents."""

    project_id: str
    incidents_indexed: int


class InvestigateRequest(BaseModel):
    """Payload to investigate a deterministic CANDIDATE finding with Gemini + RAG."""

    project_id: str = Field(..., min_length=1)
    finding: CandidateFinding


class WorkflowInvestigateRequest(BaseModel):
    """Payload to execute the LangGraph workflow on a pre-indexed finding."""

    project_id: str = Field(..., min_length=1)
    finding: CandidateFinding
    max_retries: int = Field(default=2, ge=0, le=5)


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


def get_sandbox_runner_dependency() -> Callable[[list[str], int], tuple[int, str, str, bool]] | None:
    """Return optional custom sandbox runner callback (defaults to Docker CLI runner)."""
    return None


@lru_cache(maxsize=1)
def get_graph_store() -> KnowledgeGraphStore:
    """Return shared KnowledgeGraphStore instance configured from environment settings."""
    return KnowledgeGraphStore(settings=get_settings())


@lru_cache(maxsize=1)
def get_reranker_dependency() -> Reranker:
    """Return shared cross-encoder Reranker configured from environment settings."""
    return get_reranker(get_settings())


@lru_cache(maxsize=1)
def get_hybrid_retriever() -> HybridRetriever:
    """Return shared HybridRetriever instance configured from environment settings."""
    return HybridRetriever(
        settings=get_settings(),
        graph_store=get_graph_store(),
        reranker=get_reranker_dependency(),
    )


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


@app.post("/rag/route", response_model=RouteDecision)
def rag_route_endpoint(request: RouteQueryRequest) -> RouteDecision:
    """Determine which of the five RAG pipelines should answer a query."""
    return RagPipelineRouter().route(
        request.query,
        explicit_pipeline=request.explicit_pipeline,
        finding_category=request.finding_category,
    )


@app.post("/rag/index/incidents", response_model=IncidentIndexResponse)
def rag_index_incidents_endpoint(
    request: IncidentIndexRequest,
    retriever: HybridRetriever = Depends(get_hybrid_retriever),
) -> IncidentIndexResponse:
    """Index past incidents and verified fixes into the project's `historical` pipeline."""
    indexed = retriever.index_incidents(request.project_id, request.incidents)
    return IncidentIndexResponse(
        project_id=request.project_id,
        incidents_indexed=len(indexed),
    )


@app.post("/rag/rewrite", response_model=QueryRewriteResult)
def rag_rewrite_endpoint(request: QueryRewriteRequest) -> QueryRewriteResult:
    """Rewrite an analytical query into domain-normalized, code, and contract search queries."""
    return RagQueryRewriter().rewrite_query(
        request.query,
        service=request.service,
        event=request.event,
        field=request.field,
    )


@app.post("/rag/query", response_model=RagQueryResponse)
def rag_query_endpoint(
    request: RagQueryRequest,
    retriever: HybridRetriever = Depends(get_hybrid_retriever),
) -> RagQueryResponse:
    """Run hybrid RRF retrieval with optional 5-pipeline routing, reranking, and compression."""
    if request.rewrite or request.rerank or request.compress:
        return retriever.search_advanced(
            request.project_id,
            request.query,
            top_k=request.top_k,
            filters=request.filters,
            finding_category=request.finding_category,
            use_router=request.use_router,
            expand_graph=request.expand_graph,
            rewrite=request.rewrite,
            rerank=request.rerank,
            compress=request.compress,
        )

    route: RouteDecision | None = None
    pipeline_hits: dict[str, int] = {}
    graph_expansion = None

    if request.use_router:
        results, route, pipeline_hits, graph_expansion = retriever.search_routed(
            request.project_id,
            request.query,
            top_k=request.top_k,
            filters=request.filters,
            finding_category=request.finding_category,
            expand_graph=request.expand_graph,
        )
    elif request.expand_graph:
        results, graph_expansion = retriever.search_with_graph(
            request.project_id,
            request.query,
            top_k=request.top_k,
            filters=request.filters,
        )
    else:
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
        route=route,
        pipeline_hits=pipeline_hits,
        graph_expansion=graph_expansion,
    )


@app.post("/rag/advanced-query", response_model=RagQueryResponse)
def rag_advanced_query_endpoint(
    request: AdvancedRagQueryRequest,
    retriever: HybridRetriever = Depends(get_hybrid_retriever),
) -> RagQueryResponse:
    """Execute S16 RAG pipeline: query rewrite -> 5-pipeline route -> cross-encoder rerank -> compression."""
    return retriever.search_advanced(
        request.project_id,
        request.query,
        top_k=request.top_k,
        candidate_k=request.candidate_k,
        filters=request.filters,
        finding_category=request.finding_category,
        use_router=request.use_router,
        expand_graph=request.expand_graph,
        rewrite=request.rewrite,
        rerank=request.rerank,
        compress=request.compress,
    )


@app.post("/graph/build/zip", response_model=GraphBuildResponse)
async def build_graph_from_zip(
    file: UploadFile = File(...),
    project_id: str = Form(...),
    settings: Settings = Depends(get_settings),
    store: KnowledgeGraphStore = Depends(get_graph_store),
) -> GraphBuildResponse:
    """Ingest a ZIP repository, extract ProjectModel, and populate its Neo4j knowledge graph."""
    model = await project_model_from_zip(file=file, project_id=project_id, settings=settings)
    graph = build_knowledge_graph(model, project_id=project_id)
    return store.upsert_graph(graph)


@app.post("/graph/build/project-model", response_model=GraphBuildResponse)
def build_graph_from_project_model(
    model: ProjectModel,
    store: KnowledgeGraphStore = Depends(get_graph_store),
) -> GraphBuildResponse:
    """Build and persist the Neo4j knowledge graph from an extracted ProjectModel."""
    graph = build_knowledge_graph(model, project_id=model.project_id or "default")
    return store.upsert_graph(graph)


@app.get("/graph/{project_id}", response_model=ProjectKnowledgeGraph)
def get_project_graph_endpoint(
    project_id: str,
    store: KnowledgeGraphStore = Depends(get_graph_store),
) -> ProjectKnowledgeGraph:
    """Return the persisted Neo4j knowledge subgraph scoped to project_id."""
    graph = store.get_project_graph(project_id)
    if graph is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No knowledge graph found for project '{project_id}'",
        )
    return graph


@app.post("/graph/impact", response_model=ImpactAnalysisResponse)
def graph_impact_analysis_endpoint(
    request: GraphImpactRequest,
    store: KnowledgeGraphStore = Depends(get_graph_store),
) -> ImpactAnalysisResponse:
    """Run downstream/upstream graph impact analysis for a service, API, event, field, or table."""
    return store.analyze_impact(request.project_id, request.target)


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


@app.post("/workflow/investigate-finding", response_model=WorkflowInvestigationResult)
def workflow_investigate_finding_endpoint(
    request: WorkflowInvestigateRequest,
    retriever: HybridRetriever = Depends(get_hybrid_retriever),
    llm_client: LLMClient = Depends(get_llm_dependency),
    sandbox_runner: Callable[[list[str], int], tuple[int, str, str, bool]] | None = Depends(
        get_sandbox_runner_dependency
    ),
) -> WorkflowInvestigationResult:
    """Execute full LangGraph investigation workflow on a CandidateFinding."""
    workflow = LangGraphInvestigationWorkflow(
        retriever=retriever,
        llm_client=llm_client,
        max_retries=request.max_retries,
        sandbox_runner=sandbox_runner,
    )
    try:
        return workflow.run(project_id=request.project_id, finding=request.finding)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc


@app.post("/workflow/investigate-zip", response_model=WorkflowInvestigationResult)
async def workflow_investigate_zip_endpoint(
    file: UploadFile = File(...),
    project_id: str = Form("workflow-proj"),
    max_retries: int = Form(2),
    retriever: HybridRetriever = Depends(get_hybrid_retriever),
    llm_client: LLMClient = Depends(get_llm_dependency),
    sandbox_runner: Callable[[list[str], int], tuple[int, str, str, bool]] | None = Depends(
        get_sandbox_runner_dependency
    ),
) -> WorkflowInvestigationResult:
    """Execute full LangGraph 8-stage workflow on an uploaded repository ZIP."""
    filename = file.filename or "upload.zip"
    if not filename.lower().endswith(".zip"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file must be a .zip archive",
        )
    payload = await file.read()
    workflow = LangGraphInvestigationWorkflow(
        retriever=retriever,
        llm_client=llm_client,
        max_retries=max(0, min(5, max_retries)),
        sandbox_runner=sandbox_runner,
    )
    try:
        return workflow.run(project_id=project_id, zip_bytes=payload)
    except (IngestionError, ValueError) as exc:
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
