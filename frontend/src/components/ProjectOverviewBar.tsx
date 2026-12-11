import { Activity, AlertTriangle, ArrowRight, Boxes, Play, ShieldCheck, Trash2 } from 'lucide-react';
import type {
  AnalysisReportResponse,
  AnalysisStatusResponse,
  ProjectResponse,
  ProjectServicesResponse,
} from '../types/api';
import { ProjectStatusBadge } from './StatusBadges';

const STAGES = [
  'QUEUED',
  'EXTRACTING_MODEL',
  'DETECTING',
  'INDEXING_RAG',
  'INVESTIGATING',
  'GENERATING_REPORT',
  'COMPLETED',
];

interface ProjectOverviewBarProps {
  project: ProjectResponse;
  status: AnalysisStatusResponse | null;
  servicesData: ProjectServicesResponse | null;
  report: AnalysisReportResponse | null;
  triggering: boolean;
  onTriggerAnalysis: () => void;
  onDeleteProject: () => void;
}

export function ProjectOverviewBar({
  project,
  status,
  servicesData,
  report,
  triggering,
  onTriggerAnalysis,
  onDeleteProject,
}: ProjectOverviewBarProps) {
  const jobStatus = status?.jobStatus ?? 'NONE';
  const isRunning = jobStatus === 'PENDING' || jobStatus === 'RUNNING';
  const currentStage = status?.currentStage ?? 'NOT_STARTED';
  const stageIdx = STAGES.indexOf(currentStage);

  const totalServices = report?.summary.totalServices ?? servicesData?.services.length ?? status?.totalServices ?? 0;
  const totalDeps = report?.summary.totalDependencies ?? servicesData?.dependencies.length ?? 0;
  const totalFindings = report?.summary.totalFindings ?? status?.totalFindings ?? 0;
  const verifiedFindings = report?.summary.verifiedFindings ?? 0;

  return (
    <section className="space-y-4 rounded-2xl border border-slate-800 bg-slate-900/90 p-5">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <div className="flex flex-wrap items-center gap-3">
            <h2 className="text-xl font-bold text-white">{project.name}</h2>
            <ProjectStatusBadge status={status?.projectStatus ?? project.status} />
            <span className="rounded border border-slate-700 bg-slate-950 px-2 py-0.5 font-mono text-[11px] text-slate-400">
              {project.sourceType === 'ZIP'
                ? project.archiveFilename || 'ZIP archive'
                : `${project.repoUrl} (${project.branch || 'default'})`}
            </span>
          </div>
          {project.description && (
            <p className="mt-1 text-sm text-slate-400">{project.description}</p>
          )}
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={onTriggerAnalysis}
            disabled={triggering || isRunning}
            className="inline-flex items-center gap-2 rounded-lg bg-cyan-500 px-4 py-2 text-xs font-semibold text-slate-950 transition hover:bg-cyan-400 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <Play className="h-3.5 w-3.5" />
            {isRunning ? `Analyzing (${currentStage})...` : triggering ? 'Starting...' : 'Run Semantic Audit'}
          </button>
          <button
            type="button"
            onClick={onDeleteProject}
            title="Delete project"
            aria-label="Delete project"
            className="inline-flex items-center gap-1 rounded-lg border border-slate-700 px-3 py-2 text-xs text-slate-300 transition hover:border-rose-500/50 hover:bg-rose-500/10 hover:text-rose-300"
          >
            <Trash2 className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      {jobStatus !== 'NONE' && (
        <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <span className="inline-flex items-center gap-1.5 font-medium text-slate-300">
              <Activity className="h-3.5 w-3.5 text-cyan-400" />
              Pipeline Stage: <code className="font-mono text-cyan-300">{currentStage}</code>
            </span>
            <span className="text-slate-400">
              Status: <span className="font-semibold text-slate-200">{jobStatus}</span>
            </span>
          </div>
          <div className="mt-2.5 grid grid-cols-7 gap-1.5">
            {STAGES.map((stage, idx) => {
              const active = jobStatus === 'FAILED' ? false : stageIdx >= idx;
              return (
                <div key={stage} className="space-y-1">
                  <div
                    className={`h-1.5 rounded-full transition ${
                      active ? 'bg-cyan-400' : 'bg-slate-800'
                    }`}
                  />
                  <div className="truncate text-[10px] text-slate-500">{stage}</div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {status?.errorMessage && (
        <div
          role="alert"
          className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-200"
        >
          Analysis failed: {status.errorMessage}
        </div>
      )}

      {status && status.warnings.length > 0 && (
        <div className="rounded-xl border border-amber-500/30 bg-amber-500/10 px-4 py-2.5 text-xs text-amber-200">
          <div className="flex items-center gap-1.5 font-semibold">
            <AlertTriangle className="h-3.5 w-3.5" />
            Non-fatal Analysis Warnings
          </div>
          <ul className="mt-1 list-disc space-y-0.5 pl-4 text-amber-200/90">
            {status.warnings.map((w, i) => (
              <li key={i}>{w}</li>
            ))}
          </ul>
        </div>
      )}

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3">
          <div className="text-[11px] font-medium text-slate-400 uppercase">Services</div>
          <div className="mt-1 text-2xl font-bold text-white">{totalServices}</div>
        </div>
        <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3">
          <div className="text-[11px] font-medium text-slate-400 uppercase">Service Links</div>
          <div className="mt-1 text-2xl font-bold text-white">{totalDeps}</div>
        </div>
        <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3">
          <div className="text-[11px] font-medium text-slate-400 uppercase">Findings</div>
          <div className="mt-1 text-2xl font-bold text-amber-300">{totalFindings}</div>
        </div>
        <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3">
          <div className="flex items-center gap-1 text-[11px] font-medium text-slate-400 uppercase">
            <ShieldCheck className="h-3.5 w-3.5 text-emerald-400" />
            Verified Bugs
          </div>
          <div className="mt-1 text-2xl font-bold text-emerald-300">{verifiedFindings}</div>
        </div>
      </div>

      {servicesData && (servicesData.services.length > 0 || servicesData.dependencies.length > 0) && (
        <div className="flex flex-wrap items-center gap-2 border-t border-slate-800 pt-3 text-xs">
          <span className="inline-flex items-center gap-1 font-medium text-slate-400">
            <Boxes className="h-3.5 w-3.5 text-cyan-400" />
            Topology:
          </span>
          {servicesData.services.map((svc) => (
            <span
              key={svc.id}
              className="rounded-md border border-slate-700 bg-slate-950 px-2 py-0.5 font-mono text-[11px] text-slate-200"
            >
              {svc.name}
              {svc.port ? `:${svc.port}` : ''}
            </span>
          ))}
          {servicesData.dependencies.map((dep) => (
            <span
              key={dep.id}
              className="inline-flex items-center gap-1 rounded-md border border-cyan-500/30 bg-cyan-500/10 px-2 py-0.5 font-mono text-[11px] text-cyan-200"
            >
              {dep.sourceService}
              <ArrowRight className="h-3 w-3" />
              {dep.targetService}
              {dep.channelName ? ` (${dep.channelName})` : ''}
            </span>
          ))}
        </div>
      )}
    </section>
  );
}
