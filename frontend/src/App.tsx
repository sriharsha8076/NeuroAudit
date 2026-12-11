import { useCallback, useEffect, useState } from 'react';
import { FolderGit2, LogOut, Plus, ShieldCheck } from 'lucide-react';
import { api, ApiClientError, setUnauthorizedHandler } from './api/client';
import { AuthScreen } from './components/AuthScreen';
import { DiagnosisPanel } from './components/DiagnosisPanel';
import { EvidenceViewer, type EvidenceFocusTarget } from './components/EvidenceViewer';
import { FindingsList } from './components/FindingsList';
import { ProjectOverviewBar } from './components/ProjectOverviewBar';
import { ProjectUploadModal } from './components/ProjectUploadModal';
import { ProjectStatusBadge } from './components/StatusBadges';
import { TestSandboxPanel } from './components/TestSandboxPanel';
import type {
  AnalysisReportResponse,
  AnalysisStatusResponse,
  AuthResponse,
  FindingDetailDto,
  FindingStatus,
  FindingSummaryDto,
  GeneratedTestResponse,
  ProjectResponse,
  ProjectServicesResponse,
  UserSummary,
} from './types/api';

export function App() {
  const [user, setUser] = useState<UserSummary | null>(() => {
    const raw = localStorage.getItem('neuroaudit_user');
    if (!raw) return null;
    try {
      return JSON.parse(raw) as UserSummary;
    } catch {
      return null;
    }
  });
  const [token, setToken] = useState<string | null>(() => localStorage.getItem('neuroaudit_token'));

  const [projects, setProjects] = useState<ProjectResponse[]>([]);
  const [selectedProjectId, setSelectedProjectId] = useState<string | null>(null);
  const [uploadModalOpen, setUploadModalOpen] = useState(false);

  const [status, setStatus] = useState<AnalysisStatusResponse | null>(null);
  const [servicesData, setServicesData] = useState<ProjectServicesResponse | null>(null);
  const [findings, setFindings] = useState<FindingSummaryDto[]>([]);
  const [report, setReport] = useState<AnalysisReportResponse | null>(null);

  const [selectedFindingId, setSelectedFindingId] = useState<string | null>(null);
  const [findingDetail, setFindingDetail] = useState<FindingDetailDto | null>(null);
  const [evidenceTarget, setEvidenceTarget] = useState<EvidenceFocusTarget | null>(null);
  const [findingTests, setFindingTests] = useState<GeneratedTestResponse[]>([]);

  const [statusFilter, setStatusFilter] = useState<'ALL' | FindingStatus>('ALL');
  const [severityFilter, setSeverityFilter] = useState<string>('ALL');

  const [triggeringAnalysis, setTriggeringAnalysis] = useState(false);
  const [generatingTest, setGeneratingTest] = useState(false);
  const [executingTestId, setExecutingTestId] = useState<string | null>(null);
  const [testError, setTestError] = useState<string | null>(null);
  const [globalError, setGlobalError] = useState<string | null>(null);

  const signOut = useCallback(() => {
    localStorage.removeItem('neuroaudit_token');
    localStorage.removeItem('neuroaudit_user');
    setToken(null);
    setUser(null);
    setProjects([]);
    setSelectedProjectId(null);
    setFindings([]);
    setFindingDetail(null);
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(signOut);
    return () => setUnauthorizedHandler(null);
  }, [signOut]);

  useEffect(() => {
    if (!token) return;
    api
      .me()
      .then((me) => {
        setUser(me);
        localStorage.setItem('neuroaudit_user', JSON.stringify(me));
      })
      .catch(() => {
        // Unauthorized handler signs out if token expired.
      });
  }, [token]);

  const loadProjects = useCallback(async (preferredId?: string) => {
    try {
      const list = await api.listProjects();
      setProjects(list);
      setSelectedProjectId((current) => {
        if (preferredId && list.some((p) => p.id === preferredId)) return preferredId;
        if (current && list.some((p) => p.id === current)) return current;
        return list[0]?.id ?? null;
      });
    } catch (err) {
      setGlobalError(err instanceof ApiClientError ? err.message : 'Failed to load projects');
    }
  }, []);

  useEffect(() => {
    if (token) {
      void loadProjects();
    }
  }, [token, loadProjects]);

  const loadProjectArtifacts = useCallback(async (projectId: string) => {
    try {
      const [statusRes, servicesRes, findingsRes] = await Promise.all([
        api.getProjectStatus(projectId),
        api.getProjectServices(projectId),
        api.getProjectFindings(projectId),
      ]);
      setStatus(statusRes);
      setServicesData(servicesRes);
      setFindings(findingsRes);
      setSelectedFindingId((current) => {
        if (current && findingsRes.some((f) => f.id === current)) return current;
        return findingsRes[0]?.id ?? null;
      });

      if (statusRes.jobStatus === 'COMPLETED') {
        try {
          const rep = await api.getProjectReport(projectId);
          setReport(rep);
        } catch {
          setReport(null);
        }
      } else {
        setReport(null);
      }
    } catch (err) {
      setGlobalError(err instanceof ApiClientError ? err.message : 'Failed to load project state');
    }
  }, []);

  useEffect(() => {
    if (!selectedProjectId) {
      setStatus(null);
      setServicesData(null);
      setFindings([]);
      setReport(null);
      setSelectedFindingId(null);
      return;
    }
    setGlobalError(null);
    void loadProjectArtifacts(selectedProjectId);
  }, [selectedProjectId, loadProjectArtifacts]);

  // Poll while analysis job is PENDING or RUNNING.
  useEffect(() => {
    if (!selectedProjectId || !status) return;
    if (status.jobStatus !== 'PENDING' && status.jobStatus !== 'RUNNING') return;

    const timer = window.setInterval(() => {
      api
        .getProjectStatus(selectedProjectId)
        .then((nextStatus) => {
          setStatus(nextStatus);
          if (nextStatus.jobStatus === 'COMPLETED' || nextStatus.jobStatus === 'FAILED') {
            void loadProjectArtifacts(selectedProjectId);
            void loadProjects(selectedProjectId);
          }
        })
        .catch(() => {});
    }, 1200);

    return () => window.clearInterval(timer);
  }, [selectedProjectId, status, loadProjectArtifacts, loadProjects]);

  const loadFindingWorkspace = useCallback(async (findingId: string) => {
    setTestError(null);
    try {
      const [detail, tests] = await Promise.all([
        api.getFinding(findingId),
        api.listFindingTests(findingId),
      ]);
      setFindingDetail(detail);
      setFindingTests(tests);
      const firstEv = detail.evidence[0];
      setEvidenceTarget(
        firstEv
          ? { filePath: firstEv.filePath, lineStart: firstEv.lineStart, lineEnd: firstEv.lineEnd }
          : null
      );
    } catch (err) {
      setGlobalError(err instanceof ApiClientError ? err.message : 'Failed to load finding details');
    }
  }, []);

  useEffect(() => {
    if (!selectedFindingId) {
      setFindingDetail(null);
      setFindingTests([]);
      setEvidenceTarget(null);
      return;
    }
    void loadFindingWorkspace(selectedFindingId);
  }, [selectedFindingId, loadFindingWorkspace]);

  function handleAuthenticated(auth: AuthResponse) {
    localStorage.setItem('neuroaudit_token', auth.accessToken);
    localStorage.setItem('neuroaudit_user', JSON.stringify(auth.user));
    setToken(auth.accessToken);
    setUser(auth.user);
  }

  async function handleTriggerAnalysis() {
    if (!selectedProjectId) return;
    setGlobalError(null);
    setTriggeringAnalysis(true);
    try {
      const started = await api.analyzeProject(selectedProjectId);
      setStatus(started);
      if (started.jobStatus === 'COMPLETED' || started.jobStatus === 'FAILED') {
        await loadProjectArtifacts(selectedProjectId);
      }
      await loadProjects(selectedProjectId);
    } catch (err) {
      setGlobalError(err instanceof ApiClientError ? err.message : 'Unable to start analysis');
    } finally {
      setTriggeringAnalysis(false);
    }
  }

  async function handleDeleteSelectedProject() {
    if (!selectedProjectId) return;
    setGlobalError(null);
    try {
      await api.deleteProject(selectedProjectId);
      setSelectedProjectId(null);
      await loadProjects();
    } catch (err) {
      setGlobalError(err instanceof ApiClientError ? err.message : 'Failed to delete project');
    }
  }

  async function handleGenerateTest() {
    if (!selectedFindingId) return;
    setTestError(null);
    setGeneratingTest(true);
    try {
      const created = await api.generateTest(selectedFindingId);
      setFindingTests((prev) => [created, ...prev]);
    } catch (err) {
      setTestError(err instanceof ApiClientError ? err.message : 'Test generation failed');
    } finally {
      setGeneratingTest(false);
    }
  }

  async function handleExecuteTest(testId: string) {
    if (!selectedFindingId || !selectedProjectId) return;
    setTestError(null);
    setExecutingTestId(testId);
    try {
      const updated = await api.executeTest(testId);
      setFindingTests((prev) => prev.map((t) => (t.id === testId ? updated : t)));
      await loadFindingWorkspace(selectedFindingId);
      await loadProjectArtifacts(selectedProjectId);
    } catch (err) {
      setTestError(err instanceof ApiClientError ? err.message : 'Sandbox execution failed');
    } finally {
      setExecutingTestId(null);
    }
  }

  if (!token) {
    return <AuthScreen onAuthenticated={handleAuthenticated} />;
  }

  const selectedProject = projects.find((p) => p.id === selectedProjectId) ?? null;

  return (
    <div className="flex min-h-screen flex-col bg-slate-950 text-slate-100">
      <header className="border-b border-slate-800 bg-slate-900/90 backdrop-blur">
        <div className="mx-auto flex max-w-[1440px] items-center justify-between px-4 py-3 sm:px-6">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-cyan-500/15 text-cyan-400">
              <ShieldCheck className="h-5 w-5" />
            </div>
            <div>
              <span className="text-sm font-bold tracking-tight text-white">NeuroAudit</span>
              <span className="ml-2 hidden rounded bg-slate-800 px-1.5 py-0.5 text-[10px] font-medium text-cyan-300 sm:inline">
                Semantic Reliability Platform
              </span>
            </div>
          </div>

          <div className="flex items-center gap-3">
            {user && (
              <span className="hidden text-xs text-slate-400 sm:inline">
                Signed in as <strong className="text-slate-200">{user.username}</strong>
              </span>
            )}
            <button
              type="button"
              onClick={() => setUploadModalOpen(true)}
              className="inline-flex items-center gap-1.5 rounded-lg bg-cyan-500 px-3 py-1.5 text-xs font-semibold text-slate-950 transition hover:bg-cyan-400"
            >
              <Plus className="h-3.5 w-3.5" />
              New Project
            </button>
            <button
              type="button"
              onClick={signOut}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-700 px-2.5 py-1.5 text-xs text-slate-300 transition hover:bg-slate-800"
            >
              <LogOut className="h-3.5 w-3.5" />
              Sign Out
            </button>
          </div>
        </div>
      </header>

      <div className="mx-auto flex w-full max-w-[1440px] flex-1 flex-col gap-5 px-4 py-5 sm:px-6 lg:flex-row">
        <aside className="w-full shrink-0 lg:w-64">
          <div className="rounded-2xl border border-slate-800 bg-slate-900/90 p-3">
            <div className="mb-2 flex items-center justify-between px-2 pt-1">
              <h2 className="text-xs font-semibold tracking-wider text-slate-400 uppercase">
                Projects ({projects.length})
              </h2>
            </div>

            {projects.length === 0 ? (
              <div className="rounded-xl border border-dashed border-slate-800 p-4 text-center text-xs text-slate-400">
                Upload a microservice ZIP or register a GitHub repo to begin.
              </div>
            ) : (
              <div className="space-y-1.5">
                {projects.map((p) => {
                  const active = p.id === selectedProjectId;
                  return (
                    <button
                      key={p.id}
                      type="button"
                      onClick={() => setSelectedProjectId(p.id)}
                      className={`w-full rounded-xl border p-3 text-left transition ${
                        active
                          ? 'border-cyan-500/60 bg-cyan-500/10'
                          : 'border-transparent bg-slate-950/60 hover:border-slate-800'
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="truncate text-xs font-semibold text-white">{p.name}</span>
                        <ProjectStatusBadge status={p.status} />
                      </div>
                      <div className="mt-1 truncate font-mono text-[10px] text-slate-400">
                        {p.archiveFilename || p.repoUrl || p.sourceType}
                      </div>
                    </button>
                  );
                })}
              </div>
            )}
          </div>
        </aside>

        <main className="min-w-0 flex-1 space-y-5">
          {globalError && (
            <div
              role="alert"
              className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-xs text-rose-200"
            >
              {globalError}
            </div>
          )}

          {!selectedProject ? (
            <div className="flex flex-col items-center justify-center rounded-2xl border border-dashed border-slate-800 bg-slate-900/50 px-6 py-20 text-center">
              <FolderGit2 className="h-10 w-10 text-cyan-400/70" />
              <h3 className="mt-4 text-lg font-semibold text-white">No Project Selected</h3>
              <p className="mt-1.5 max-w-md text-xs text-slate-400">
                Upload a Spring Boot microservices ZIP archive (such as ChargeSphere) or connect a
                public GitHub repository to extract its cross-service topology and run semantic
                verification.
              </p>
              <button
                type="button"
                onClick={() => setUploadModalOpen(true)}
                className="mt-5 inline-flex items-center gap-2 rounded-lg bg-cyan-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-cyan-400"
              >
                <Plus className="h-4 w-4" />
                Upload Repository ZIP
              </button>
            </div>
          ) : (
            <>
              <ProjectOverviewBar
                project={selectedProject}
                status={status}
                servicesData={servicesData}
                report={report}
                triggering={triggeringAnalysis}
                onTriggerAnalysis={handleTriggerAnalysis}
                onDeleteProject={handleDeleteSelectedProject}
              />

              <div className="grid gap-5 xl:grid-cols-12">
                <div className="xl:col-span-4">
                  <FindingsList
                    findings={findings}
                    selectedFindingId={selectedFindingId}
                    statusFilter={statusFilter}
                    severityFilter={severityFilter}
                    onStatusFilterChange={setStatusFilter}
                    onSeverityFilterChange={setSeverityFilter}
                    onSelectFinding={setSelectedFindingId}
                  />
                </div>

                <div className="space-y-5 xl:col-span-8">
                  {!findingDetail ? (
                    <div className="rounded-2xl border border-slate-800 bg-slate-900/60 px-6 py-16 text-center text-xs text-slate-400">
                      Select a finding to inspect file/line evidence, AI diagnosis, and sandboxed
                      verification tests.
                    </div>
                  ) : (
                    <>
                      <EvidenceViewer
                        projectId={selectedProject.id}
                        evidence={findingDetail.evidence}
                        target={evidenceTarget}
                        onSelectTarget={setEvidenceTarget}
                      />

                      <DiagnosisPanel
                        diagnosis={findingDetail.diagnosis}
                        onJumpToCitation={(target) => setEvidenceTarget(target)}
                      />

                      <TestSandboxPanel
                        tests={findingTests}
                        generating={generatingTest}
                        executingTestId={executingTestId}
                        error={testError}
                        onGenerateTest={handleGenerateTest}
                        onExecuteTest={handleExecuteTest}
                      />
                    </>
                  )}
                </div>
              </div>
            </>
          )}
        </main>
      </div>

      <ProjectUploadModal
        open={uploadModalOpen}
        onClose={() => setUploadModalOpen(false)}
        onCreated={(created) => {
          void loadProjects(created.id);
        }}
      />
    </div>
  );
}

export default App;
