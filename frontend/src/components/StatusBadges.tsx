import { AlertTriangle, CheckCircle2, Clock, HelpCircle, ShieldAlert, XCircle } from 'lucide-react';
import type { FindingStatus, ProjectStatus, Severity } from '../types/api';

export function SeverityBadge({ severity }: { severity: Severity }) {
  const norm = severity.toUpperCase();
  const styles: Record<string, string> = {
    CRITICAL: 'bg-rose-500/15 text-rose-300 border-rose-500/40',
    HIGH: 'bg-orange-500/15 text-orange-300 border-orange-500/40',
    MEDIUM: 'bg-amber-500/15 text-amber-300 border-amber-500/40',
    LOW: 'bg-sky-500/15 text-sky-300 border-sky-500/40',
  };
  const cls = styles[norm] ?? 'bg-slate-800 text-slate-300 border-slate-700';

  return (
    <span
      className={`inline-flex items-center gap-1 rounded border px-2 py-0.5 text-[11px] font-semibold tracking-wider uppercase ${cls}`}
    >
      <ShieldAlert className="h-3 w-3" />
      {norm}
    </span>
  );
}

export function FindingStatusBadge({ status }: { status: FindingStatus }) {
  if (status === 'VERIFIED') {
    return (
      <span className="inline-flex items-center gap-1 rounded border border-emerald-500/40 bg-emerald-500/15 px-2 py-0.5 text-[11px] font-semibold tracking-wider text-emerald-300 uppercase">
        <CheckCircle2 className="h-3 w-3" />
        VERIFIED
      </span>
    );
  }
  if (status === 'SUSPECTED') {
    return (
      <span className="inline-flex items-center gap-1 rounded border border-amber-500/40 bg-amber-500/15 px-2 py-0.5 text-[11px] font-semibold tracking-wider text-amber-300 uppercase">
        <AlertTriangle className="h-3 w-3" />
        SUSPECTED
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 rounded border border-cyan-500/40 bg-cyan-500/15 px-2 py-0.5 text-[11px] font-semibold tracking-wider text-cyan-300 uppercase">
      <HelpCircle className="h-3 w-3" />
      CANDIDATE
    </span>
  );
}

export function ProjectStatusBadge({ status }: { status: ProjectStatus | string }) {
  const norm = status.toUpperCase();
  if (norm === 'COMPLETED') {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 px-2 py-0.5 text-[11px] font-medium text-emerald-300">
        <CheckCircle2 className="h-3 w-3" />
        Completed
      </span>
    );
  }
  if (norm === 'RUNNING' || norm === 'PENDING') {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-cyan-500/15 px-2 py-0.5 text-[11px] font-medium text-cyan-300">
        <Clock className="h-3 w-3 animate-spin" />
        {norm === 'PENDING' ? 'Queued' : 'Analyzing'}
      </span>
    );
  }
  if (norm === 'FAILED') {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-rose-500/15 px-2 py-0.5 text-[11px] font-medium text-rose-300">
        <XCircle className="h-3 w-3" />
        Failed
      </span>
    );
  }
  return (
    <span className="inline-flex items-center rounded-full bg-slate-800 px-2 py-0.5 text-[11px] font-medium text-slate-300">
      Ready
    </span>
  );
}
