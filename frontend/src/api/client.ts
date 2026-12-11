import type {
  AnalysisReportResponse,
  AnalysisStatusResponse,
  AuthResponse,
  FindingDetailDto,
  FindingSummaryDto,
  GeneratedTestResponse,
  ProjectFileContentResponse,
  ProjectResponse,
  ProjectServicesResponse,
  RagTraceResponse,
  SourceType,
  UserSummary,
} from '../types/api';

const RAW_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined) || '/api';
const API_BASE = RAW_BASE.endsWith('/') ? RAW_BASE.slice(0, -1) : RAW_BASE;

export class ApiClientError extends Error {
  status: number;
  fieldErrors: Record<string, string>;

  constructor(status: number, message: string, fieldErrors: Record<string, string> = {}) {
    super(message);
    this.status = status;
    this.fieldErrors = fieldErrors;
  }
}

let unauthorizedHandler: (() => void) | null = null;

export function setUnauthorizedHandler(handler: (() => void) | null): void {
  unauthorizedHandler = handler;
}

function getToken(): string | null {
  return localStorage.getItem('neuroaudit_token');
}

async function request<T>(path: string, init: RequestInit = {}, skipAuth = false): Promise<T> {
  const headers = new Headers(init.headers);
  if (!skipAuth) {
    const token = getToken();
    if (token) {
      headers.set('Authorization', `Bearer ${token}`);
    }
  }
  if (init.body && !(init.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }

  const response = await fetch(`${API_BASE}${path}`, { ...init, headers });
  if (response.status === 401 && !skipAuth && unauthorizedHandler) {
    unauthorizedHandler();
  }

  if (response.status === 204) {
    return undefined as T;
  }

  const text = await response.text();
  let parsed: unknown = null;
  if (text) {
    try {
      parsed = JSON.parse(text);
    } catch {
      parsed = text;
    }
  }

  if (!response.ok) {
    const errObj =
      parsed && typeof parsed === 'object' ? (parsed as Record<string, unknown>) : null;
    const msg =
      (errObj?.message as string) ||
      (errObj?.detail as string) ||
      (typeof parsed === 'string' && parsed) ||
      `Request failed with status ${response.status}`;
    const fieldErrors =
      errObj?.fieldErrors && typeof errObj.fieldErrors === 'object'
        ? (errObj.fieldErrors as Record<string, string>)
        : {};
    throw new ApiClientError(response.status, msg, fieldErrors);
  }

  return parsed as T;
}

export const api = {
  register(username: string, email: string, password: string): Promise<AuthResponse> {
    return request(
      '/auth/register',
      { method: 'POST', body: JSON.stringify({ username, email, password }) },
      true
    );
  },

  login(usernameOrEmail: string, password: string): Promise<AuthResponse> {
    return request(
      '/auth/login',
      { method: 'POST', body: JSON.stringify({ usernameOrEmail, password }) },
      true
    );
  },

  me(): Promise<UserSummary> {
    return request('/auth/me');
  },

  listProjects(): Promise<ProjectResponse[]> {
    return request('/projects');
  },

  createProject(payload: {
    name: string;
    description?: string;
    sourceType: SourceType;
    repoUrl?: string;
    branch?: string;
  }): Promise<ProjectResponse> {
    return request('/projects', { method: 'POST', body: JSON.stringify(payload) });
  },

  uploadProjectZip(file: File, name?: string, description?: string): Promise<ProjectResponse> {
    const form = new FormData();
    form.append('file', file);
    if (name && name.trim()) {
      form.append('name', name.trim());
    }
    if (description && description.trim()) {
      form.append('description', description.trim());
    }
    return request('/projects/upload', { method: 'POST', body: form });
  },

  deleteProject(projectId: string): Promise<void> {
    return request(`/projects/${projectId}`, { method: 'DELETE' });
  },

  analyzeProject(projectId: string): Promise<AnalysisStatusResponse> {
    return request(`/projects/${projectId}/analyze`, { method: 'POST' });
  },

  getProjectStatus(projectId: string): Promise<AnalysisStatusResponse> {
    return request(`/projects/${projectId}/status`);
  },

  getProjectServices(projectId: string): Promise<ProjectServicesResponse> {
    return request(`/projects/${projectId}/services`);
  },

  getProjectFindings(projectId: string): Promise<FindingSummaryDto[]> {
    return request(`/projects/${projectId}/findings`);
  },

  getProjectReport(projectId: string): Promise<AnalysisReportResponse> {
    return request(`/projects/${projectId}/report`);
  },

  getProjectRagTrace(projectId: string): Promise<RagTraceResponse> {
    return request(`/projects/${projectId}/rag-trace`);
  },

  getProjectFileContent(projectId: string, filePath: string): Promise<ProjectFileContentResponse> {
    const encoded = encodeURIComponent(filePath);
    return request(`/projects/${projectId}/file-content?path=${encoded}`);
  },

  getFinding(findingId: string): Promise<FindingDetailDto> {
    return request(`/findings/${findingId}`);
  },

  generateTest(findingId: string): Promise<GeneratedTestResponse> {
    return request(`/findings/${findingId}/generate-test`, { method: 'POST' });
  },

  listFindingTests(findingId: string): Promise<GeneratedTestResponse[]> {
    return request(`/findings/${findingId}/tests`);
  },

  executeTest(testId: string): Promise<GeneratedTestResponse> {
    return request(`/tests/${testId}/execute`, { method: 'POST' });
  },
};
