import { ArrowRightLeft, Search } from 'lucide-react';
import type { FindingStatus, FindingSummaryDto } from '../types/api';
import { FindingStatusBadge, SeverityBadge } from './StatusBadges';

interface FindingsListProps {
  findings: FindingSummaryDto[];
  selectedFindingId: string | null;
  statusFilter: 'ALL' | FindingStatus;
  severityFilter: string;
  onStatusFilterChange: (next: 'ALL' | FindingStatus) => void;
  onSeverityFilterChange: (next: string) => void;
  onSelectFinding: (findingId: string) => void;
}

export function FindingsList({
  findings,
  selectedFindingId,
  statusFilter,
  severityFilter,
  onStatusFilterChange,
  onSeverityFilterChange,
  onSelectFinding,
}: FindingsListProps) {
  const filtered = findings.filter((f) => {
    if (statusFilter !== 'ALL' && f.status !== statusFilter) {
      return false;
    }
    if (severityFilter !== 'ALL' && f.severity.toUpperCase() !== severityFilter) {
      return false;
    }
    return true;
  });

  return (
    <div className="flex flex-col rounded-2xl border border-slate-800 bg-slate-900/90">
      <div className="border-b border-slate-800 p-4">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-semibold text-white">
            Semantic Findings ({filtered.length})
          </h3>
        </div>
        <div className="mt-3 grid grid-cols-2 gap-2">
          <select
            aria-label="Filter by status"
            value={statusFilter}
            onChange={(e) => onStatusFilterChange(e.target.value as 'ALL' | FindingStatus)}
            className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-200 focus:border-cyan-500 focus:outline-none"
          >
            <option value="ALL">All Statuses</option>
            <option value="VERIFIED">VERIFIED</option>
            <option value="SUSPECTED">SUSPECTED</option>
            <option value="CANDIDATE">CANDIDATE</option>
          </select>
          <select
            aria-label="Filter by severity"
            value={severityFilter}
            onChange={(e) => onSeverityFilterChange(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-200 focus:border-cyan-500 focus:outline-none"
          >
            <option value="ALL">All Severities</option>
            <option value="CRITICAL">CRITICAL</option>
            <option value="HIGH">HIGH</option>
            <option value="MEDIUM">MEDIUM</option>
            <option value="LOW">LOW</option>
          </select>
        </div>
      </div>

      <div className="max-h-[680px] divide-y divide-slate-800 overflow-y-auto">
        {filtered.length === 0 ? (
          <div className="flex flex-col items-center justify-center px-6 py-12 text-center">
            <Search className="h-7 w-7 text-slate-600" />
            <p className="mt-2 text-sm font-medium text-slate-300">No findings match</p>
            <p className="mt-1 text-xs text-slate-500">
              Run a semantic audit or clear filters to inspect detections.
            </p>
          </div>
        ) : (
          filtered.map((finding) => {
            const selected = finding.id === selectedFindingId;
            return (
              <button
                key={finding.id}
                type="button"
                onClick={() => onSelectFinding(finding.id)}
                className={`w-full p-4 text-left transition ${
                  selected
                    ? 'border-l-2 border-l-cyan-400 bg-cyan-500/10'
                    : 'hover:bg-slate-800/50'
                }`}
              >
                <div className="flex flex-wrap items-center gap-1.5">
                  <SeverityBadge severity={finding.severity} />
                  <FindingStatusBadge status={finding.status} />
                </div>
                <div className="mt-2 text-sm font-semibold text-white">{finding.title}</div>
                <p className="mt-1 line-clamp-2 text-xs text-slate-400">{finding.summary}</p>
                <div className="mt-2.5 flex flex-wrap items-center gap-2 text-[11px]">
                  <span className="rounded bg-slate-950 px-1.5 py-0.5 font-mono text-slate-300">
                    {finding.eventName}.{finding.fieldName}
                  </span>
                  {finding.producerUnit && finding.consumerUnit && (
                    <span className="inline-flex items-center gap-1 rounded bg-amber-500/10 px-1.5 py-0.5 font-mono text-amber-300">
                      {finding.producerUnit}
                      <ArrowRightLeft className="h-3 w-3" />
                      {finding.consumerUnit}
                      {finding.scaleFactor ? ` (${finding.scaleFactor}×)` : ''}
                    </span>
                  )}
                </div>
              </button>
            );
          })
        )}
      </div>
    </div>
  );
}
