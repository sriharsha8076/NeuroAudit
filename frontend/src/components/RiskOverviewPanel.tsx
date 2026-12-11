import { BarChart3, ShieldAlert } from 'lucide-react';
import type { FindingSummaryDto } from '../types/api';

interface RiskOverviewPanelProps {
  findings: FindingSummaryDto[];
  findingsBySeverity?: Record<string, number>;
  findingsByCategory?: Record<string, number>;
}

const SEVERITY_ORDER = ['CRITICAL', 'HIGH', 'MEDIUM', 'LOW'] as const;
const SEVERITY_BAR_STYLES: Record<string, string> = {
  CRITICAL: 'bg-rose-500',
  HIGH: 'bg-amber-500',
  MEDIUM: 'bg-yellow-500',
  LOW: 'bg-sky-500',
};

export function RiskOverviewPanel({
  findings,
  findingsBySeverity,
  findingsByCategory,
}: RiskOverviewPanelProps) {
  const sevCounts: Record<string, number> = findingsBySeverity
    ? { ...findingsBySeverity }
    : {};
  const catCounts: Record<string, number> = findingsByCategory
    ? { ...findingsByCategory }
    : {};

  if (!findingsBySeverity) {
    for (const f of findings) {
      const k = f.severity.toUpperCase();
      sevCounts[k] = (sevCounts[k] ?? 0) + 1;
    }
  }
  if (!findingsByCategory) {
    for (const f of findings) {
      catCounts[f.category] = (catCounts[f.category] ?? 0) + 1;
    }
  }

  const total = findings.length || Object.values(sevCounts).reduce((a, b) => a + b, 0);
  const verified = findings.filter((f) => f.status === 'VERIFIED').length;
  const suspected = findings.filter((f) => f.status === 'SUSPECTED').length;
  const candidate = findings.filter((f) => f.status === 'CANDIDATE').length;
  const categories = Object.entries(catCounts).sort((a, b) => b[1] - a[1]);

  return (
    <section className="grid gap-4 rounded-2xl border border-slate-800 bg-slate-900/90 p-5 md:grid-cols-2">
      <div className="space-y-3">
        <div className="flex items-center gap-2 border-b border-slate-800 pb-2">
          <ShieldAlert className="h-4 w-4 text-rose-400" />
          <h3 className="text-sm font-semibold text-white">Severity Distribution</h3>
        </div>

        <div className="space-y-2.5">
          {SEVERITY_ORDER.map((sev) => {
            const count = sevCounts[sev] ?? 0;
            const pct = total > 0 ? Math.round((count / total) * 100) : 0;
            return (
              <div key={sev} className="space-y-1">
                <div className="flex justify-between text-xs">
                  <span className="font-mono text-slate-300">{sev}</span>
                  <span className="font-mono text-slate-400">
                    {count} ({pct}%)
                  </span>
                </div>
                <div className="h-2 w-full overflow-hidden rounded-full bg-slate-950">
                  <div
                    className={`h-full rounded-full transition-all ${SEVERITY_BAR_STYLES[sev] ?? 'bg-cyan-500'}`}
                    style={{ width: `${pct}%` }}
                  />
                </div>
              </div>
            );
          })}
        </div>
      </div>

      <div className="space-y-3">
        <div className="flex items-center gap-2 border-b border-slate-800 pb-2">
          <BarChart3 className="h-4 w-4 text-cyan-400" />
          <h3 className="text-sm font-semibold text-white">Verification & Categories</h3>
        </div>

        <div className="grid grid-cols-3 gap-2 text-center">
          <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/10 p-2.5">
            <div className="text-lg font-bold text-emerald-300">{verified}</div>
            <div className="text-[10px] font-medium text-emerald-200 uppercase">VERIFIED</div>
          </div>
          <div className="rounded-xl border border-amber-500/30 bg-amber-500/10 p-2.5">
            <div className="text-lg font-bold text-amber-300">{suspected}</div>
            <div className="text-[10px] font-medium text-amber-200 uppercase">SUSPECTED</div>
          </div>
          <div className="rounded-xl border border-sky-500/30 bg-sky-500/10 p-2.5">
            <div className="text-lg font-bold text-sky-300">{candidate}</div>
            <div className="text-[10px] font-medium text-sky-200 uppercase">CANDIDATE</div>
          </div>
        </div>

        <div className="space-y-1.5 pt-1">
          <div className="text-[11px] font-semibold tracking-wider text-slate-400 uppercase">
            Semantic Categories
          </div>
          {categories.length === 0 ? (
            <div className="text-xs text-slate-500">No semantic mismatches flagged.</div>
          ) : (
            <div className="flex flex-wrap gap-1.5">
              {categories.map(([cat, count]) => (
                <span
                  key={cat}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1 font-mono text-[11px] text-slate-200"
                >
                  <span>{cat}</span>
                  <span className="rounded bg-slate-800 px-1.5 text-[10px] text-cyan-300">
                    {count}
                  </span>
                </span>
              ))}
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
