import { AlertCircle, CheckCircle2, Download, ShieldAlert } from 'lucide-react';
import type { AnalysisReportResponse, FindingSummaryDto } from '../types/api';
import { RiskOverviewPanel } from './RiskOverviewPanel';

interface ProjectHealthReportPageProps {
  report: AnalysisReportResponse | null;
  findings: FindingSummaryDto[];
}

function riskBadgeStyle(risk: string): string {
  switch (risk.toUpperCase()) {
    case 'CRITICAL':
      return 'border-rose-500/40 bg-rose-500/15 text-rose-200';
    case 'HIGH':
      return 'border-amber-500/40 bg-amber-500/15 text-amber-200';
    case 'MODERATE':
      return 'border-yellow-500/40 bg-yellow-500/15 text-yellow-200';
    default:
      return 'border-emerald-500/40 bg-emerald-500/15 text-emerald-200';
  }
}

export function ProjectHealthReportPage({ report, findings }: ProjectHealthReportPageProps) {
  if (!report) {
    return (
      <section className="rounded-2xl border border-slate-800 bg-slate-900/90 p-8 text-center text-xs text-slate-400">
        No health report is available yet. Run a semantic audit on this project to generate its
        report snapshot.
      </section>
    );
  }

  function handleExportJson() {
    if (!report) return;
    const blob = new Blob([JSON.stringify(report, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${report.projectName.toLowerCase().replace(/\s+/g, '-')}-health-report.json`;
    a.click();
    URL.revokeObjectURL(url);
  }

  const coveragePct = Math.round((report.verificationRate ?? 0) * 100);

  return (
    <div className="space-y-5">
      <section className="rounded-2xl border border-slate-800 bg-slate-900/90 p-5">
        <div className="flex flex-wrap items-center justify-between gap-4 border-b border-slate-800 pb-4">
          <div>
            <h3 className="text-base font-bold text-white">
              Project Health Report — {report.projectName}
            </h3>
            <p className="mt-0.5 text-xs text-slate-400">
              Snapshot generated at {new Date(report.createdAt).toLocaleString()} · Status{' '}
              <span className="font-mono text-slate-300">{report.projectStatus}</span>
            </p>
          </div>
          <button
            type="button"
            onClick={handleExportJson}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs font-medium text-slate-200 transition hover:border-cyan-500/50 hover:text-cyan-300"
          >
            <Download className="h-3.5 w-3.5" />
            Export JSON Report
          </button>
        </div>

        <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-4">
            <div className="text-[11px] font-semibold tracking-wider text-slate-400 uppercase">
              Semantic Health Score
            </div>
            <div className="mt-1.5 flex items-baseline gap-2">
              <span className="text-3xl font-bold text-white">{report.healthScore}</span>
              <span className="text-xs text-slate-500">/ 100</span>
            </div>
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-4">
            <div className="text-[11px] font-semibold tracking-wider text-slate-400 uppercase">
              Overall Risk Level
            </div>
            <div className="mt-2">
              <span
                className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-semibold ${riskBadgeStyle(report.riskLevel)}`}
              >
                <ShieldAlert className="h-3.5 w-3.5" />
                {report.riskLevel}
              </span>
            </div>
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-4">
            <div className="text-[11px] font-semibold tracking-wider text-slate-400 uppercase">
              Sandbox Verification Rate
            </div>
            <div className="mt-1.5 text-2xl font-bold text-emerald-300">{coveragePct}%</div>
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-4">
            <div className="text-[11px] font-semibold tracking-wider text-slate-400 uppercase">
              Topology Audited
            </div>
            <div className="mt-1.5 text-sm font-semibold text-slate-200">
              {report.summary.totalServices} services · {report.summary.totalDependencies} edges
            </div>
          </div>
        </div>
      </section>

      <RiskOverviewPanel
        findings={findings}
        findingsBySeverity={report.summary.findingsBySeverity}
        findingsByCategory={report.summary.findingsByCategory}
      />

      <section className="rounded-2xl border border-slate-800 bg-slate-900/90 p-5">
        <h4 className="mb-3 text-sm font-semibold text-white">Per-Service Risk Breakdown</h4>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-slate-800 text-[11px] text-slate-400 uppercase">
                <th className="py-2 pr-4">Service</th>
                <th className="py-2 pr-4">Port</th>
                <th className="py-2 pr-4">Inbound / Outbound</th>
                <th className="py-2 pr-4">Findings</th>
                <th className="py-2 pr-4">Verified</th>
                <th className="py-2">Risk</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {report.serviceBreakdown.map((row) => (
                <tr key={row.name} className="text-slate-200">
                  <td className="py-2.5 pr-4 font-semibold">{row.name}</td>
                  <td className="py-2.5 pr-4 font-mono text-slate-400">
                    {row.port ?? '—'}
                  </td>
                  <td className="py-2.5 pr-4 font-mono text-slate-300">
                    {row.inboundDependencies} in / {row.outboundDependencies} out
                  </td>
                  <td className="py-2.5 pr-4 font-mono">
                    {row.totalFindings} ({row.criticalFindings} crit)
                  </td>
                  <td className="py-2.5 pr-4 font-mono text-emerald-300">{row.verifiedFindings}</td>
                  <td className="py-2.5">
                    <span
                      className={`inline-flex rounded border px-2 py-0.5 text-[10px] font-semibold ${riskBadgeStyle(row.riskLevel)}`}
                    >
                      {row.riskLevel}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="space-y-3 rounded-2xl border border-slate-800 bg-slate-900/90 p-5">
        <h4 className="text-sm font-semibold text-white">Actionable Audit Recommendations</h4>
        <ul className="space-y-2">
          {report.recommendations.map((rec, idx) => (
            <li
              key={idx}
              className="flex items-start gap-2 rounded-xl border border-slate-800 bg-slate-950/70 px-3 py-2 text-xs text-slate-200"
            >
              <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-cyan-400" />
              <span>{rec}</span>
            </li>
          ))}
        </ul>

        {report.summary.warnings.length > 0 && (
          <div className="space-y-1.5 pt-2">
            <div className="flex items-center gap-1.5 text-xs font-semibold text-amber-300">
              <AlertCircle className="h-3.5 w-3.5" />
              Pipeline Warnings ({report.summary.warnings.length})
            </div>
            {report.summary.warnings.map((w, idx) => (
              <div
                key={idx}
                className="rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-1.5 font-mono text-[11px] text-amber-200"
              >
                {w}
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
