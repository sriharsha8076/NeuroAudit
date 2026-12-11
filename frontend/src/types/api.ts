export type SourceType = 'ZIP' | 'GITHUB';
export type ProjectStatus = 'CREATED' | 'PENDING' | 'RUNNING' | 'COMPLETED' | 'FAILED';
export type FindingStatus = 'CANDIDATE' | 'SUSPECTED' | 'VERIFIED';
export type Severity = 'CRITICAL' | 'HIGH' | 'MEDIUM' | 'LOW' | string;

export interface UserSummary {
  id: string;
  username: string;
  email: string;
  role: string;
  createdAt: string;
}

export interface AuthResponse {
  accessToken: string;
  tokenType: string;
  expiresInMs: number;
  user: UserSummary;
}

export interface ProjectResponse {
  id: string;
  name: string;
  description: string | null;
  sourceType: SourceType;
  repoUrl: string | null;
  branch: string | null;
  archiveFilename: string | null;
  status: ProjectStatus;
  createdAt: string;
  updatedAt: string;
}

export interface ServiceDto {
  id: string;
  name: string;
  rootPath: string;
  artifactId: string | null;
  port: number | null;
  metadataJson: string;
}

export interface DependencyDto {
  id: string;
  sourceService: string;
  targetService: string;
  dependencyType: string;
  channelName: string | null;
  eventName: string | null;
  evidenceFile: string | null;
  evidenceLineStart: number | null;
  evidenceLineEnd: number | null;
}

export interface ProjectServicesResponse {
  projectId: string;
  services: ServiceDto[];
  dependencies: DependencyDto[];
}

export interface FileLineDto {
  lineNumber: number;
  content: string;
}

export interface ProjectFileContentResponse {
  projectId: string;
  filePath: string;
  available: boolean;
  totalLines: number;
  lines: FileLineDto[];
}

export interface AnalysisStatusResponse {
  jobId: string | null;
  projectId: string;
  projectStatus: ProjectStatus;
  jobStatus: 'NONE' | 'PENDING' | 'RUNNING' | 'COMPLETED' | 'FAILED';
  currentStage: string;
  totalServices: number;
  totalFindings: number;
  warnings: string[];
  errorMessage: string | null;
  startedAt: string | null;
  completedAt: string | null;
  createdAt: string;
}

export interface EvidenceDto {
  id: string;
  findingId: string;
  filePath: string;
  lineStart: number;
  lineEnd: number;
  serviceName: string;
  role: string;
  sourceKind: string;
  detail: string;
}

export interface CitationRef {
  file_path: string;
  line_start: number;
  line_end: number;
  quote?: string | null;
}

export interface ClaimWithCitation {
  claim: string;
  citations: CitationRef[];
}

export interface SuggestedFix {
  summary: string;
  steps: string[];
  target_files: string[];
  requires_human_approval: boolean;
  citations: CitationRef[];
}

export interface DiagnosisOutput {
  what: ClaimWithCitation;
  origin: ClaimWithCitation;
  impact: ClaimWithCitation;
  why: ClaimWithCitation;
  fix: SuggestedFix;
  confidence: number;
  claims: ClaimWithCitation[];
}

export interface ValidatedDiagnosis {
  finding_id: string;
  project_id?: string | null;
  status: FindingStatus;
  rewritten_queries: string[];
  diagnosis: DiagnosisOutput;
  validated_citations_count: number;
  rejected_claims: string[];
  injection_attempts_detected: number;
  retrieved_chunk_ids: string[];
}

export interface FindingSummaryDto {
  id: string;
  projectId: string;
  analysisJobId: string | null;
  externalFindingId: string;
  status: FindingStatus;
  category: string;
  severity: Severity;
  services: string[];
  eventName: string;
  topic: string;
  fieldName: string;
  producerUnit: string | null;
  consumerUnit: string | null;
  scaleFactor: number | null;
  title: string;
  summary: string;
  hasDiagnosis: boolean;
  createdAt: string;
  updatedAt: string;
}

export interface FindingDetailDto {
  id: string;
  projectId: string;
  analysisJobId: string | null;
  externalFindingId: string;
  status: FindingStatus;
  category: string;
  severity: Severity;
  services: string[];
  eventName: string;
  topic: string;
  fieldName: string;
  producerUnit: string | null;
  consumerUnit: string | null;
  scaleFactor: number | null;
  title: string;
  summary: string;
  diagnosis: ValidatedDiagnosis | null;
  evidence: EvidenceDto[];
  createdAt: string;
  updatedAt: string;
}

export interface EvidenceSpan {
  file_path: string;
  line_start: number;
  line_end: number;
  detail?: string | null;
}

export interface GeneratedTestResponse {
  id: string;
  findingId: string;
  findingStatus: FindingStatus;
  externalTestId: string;
  language: string;
  junitFilename: string;
  junitCode: string;
  contractTestFilename: string;
  contractTestCode: string;
  citations: EvidenceSpan[];
  executed: boolean;
  reproduced: boolean | null;
  resultingStatus: FindingStatus | null;
  exitCode: number | null;
  timedOut: boolean;
  sandboxImage: string | null;
  dockerFlags: string[];
  stdout: string | null;
  stderr: string | null;
  durationMs: number | null;
  createdAt: string;
  executedAt: string | null;
}

export interface ReportSummary {
  totalServices: number;
  totalDependencies: number;
  totalFindings: number;
  verifiedFindings: number;
  suspectedFindings: number;
  candidateFindings: number;
  findingsBySeverity: Record<string, number>;
  findingsByCategory: Record<string, number>;
  services: string[];
  warnings: string[];
}

export interface ServiceHealthSummary {
  name: string;
  port: number | null;
  inboundDependencies: number;
  outboundDependencies: number;
  totalFindings: number;
  criticalFindings: number;
  verifiedFindings: number;
  riskLevel: string;
}

export interface RagRetrievalTraceItem {
  findingId: string;
  externalFindingId: string;
  title: string;
  category: string;
  severity: Severity;
  status: FindingStatus;
  hasDiagnosis: boolean;
  rewrittenQueries: string[];
  retrievedChunkIds: string[];
  validatedCitationsCount: number;
  rejectedClaims: string[];
  injectionAttemptsDetected: number;
  confidence: number | null;
  targetFiles: string[];
}

export interface RagTraceResponse {
  projectId: string;
  projectName: string;
  jobStatus: string;
  currentStage: string;
  totalTraces: number;
  totalValidatedCitations: number;
  totalInjectionsBlocked: number;
  traces: RagRetrievalTraceItem[];
}

export interface AnalysisReportResponse {
  reportId: string;
  projectId: string;
  projectName: string;
  projectStatus: ProjectStatus;
  analysisJobId: string | null;
  summary: ReportSummary;
  healthScore: number;
  riskLevel: string;
  verificationRate: number;
  serviceBreakdown: ServiceHealthSummary[];
  ragTraces: RagRetrievalTraceItem[];
  recommendations: string[];
  createdAt: string;
}
