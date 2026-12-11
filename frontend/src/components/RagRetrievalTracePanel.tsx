import { CheckCircle2, FileSearch, Layers, Search, ShieldCheck } from 'lucide-react';
import type { RagTraceResponse } from '../types/api';
import { FindingStatusBadge, SeverityBadge } from './StatusBadges';

interface RagRetrievalTracePanelProps {
  traceData: RagTraceResponse | null;
}

const PIPELINE_STEPS = [
  'Detect',
  'Rewrite',
  '5-Pipeline RAG',
  'Graph Expand',
  'Rerank & Compress',
  'Citation Guard',
  'Sandbox Verify',
];

export function RagRetrievalTracePanel({ traceData }: RagRetrievalTracePanelProps) {
  return (
    <section className="space-y-4 rounded-2xl border border-slate-800 bg-slate-900/90 p-5">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-3">
        <div className="flex items-center gap-2">
          <Layers className="h-4 w-4 text-cyan-400" />
          <h3 className="text-sm font-semibold text-white">RAG Retrieval & Grounding Trace</h3>
        </div>
        {traceData && (
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <span className="rounded border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-emerald-300">
              {traceData.totalValidatedCitations} cited spans
            </span>
            <span className="rounded border border-amber-500/30 bg-amber-500/10 px-2 py-0.5 text-amber-200">
              {traceData.totalInjectionsBlocked} injections neutralized
            </span>
          </div>
        )}
      </div>

      <div className="grid grid-cols-2 gap-1.5 sm:grid-cols-4 lg:grid-cols-7">
        {PIPELINE_STEPS.map((stage, idx) => (
          <div
            key={stage}
            className="flex items-center gap-1.5 rounded-lg border border-slate-800 bg-slate-950/70 px-2.5 py-1.5 text-[11px] text-slate-300"
          >
            <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-cyan-400" />
            <span className="truncate">
              {idx + 1}. {stage}
            </span>
          </div>
        ))}
      </div>

      {!traceData || traceData.traces.length === 0 ? (
        <div className="rounded-xl border border-dashed border-slate-800 p-6 text-center text-xs text-slate-400">
          No RAG investigation traces recorded yet for this project. Run semantic audit to populate
          rewritten queries and retrieved evidence spans.
        </div>
      ) : (
        <div className="space-y-3">
          {traceData.traces.map((item) => (
            <div
              key={item.findingId}
              className="space-y-3 rounded-xl border border-slate-800 bg-slate-950/75 p-4"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <SeverityBadge severity={item.severity} />
                  <FindingStatusBadge status={item.status} />
                  <span className="text-xs font-semibold text-white">{item.title}</span>
                </div>
                <span className="font-mono text-[11px] text-slate-400">
                  {item.category}
                  {item.confidence != null ? ` · conf ${(item.confidence * 100).toFixed(0)}%` : ''}
                </span>
              </div>

              {!item.hasDiagnosis ? (
                <p className="text-xs text-slate-400">
                  Deterministic candidate recorded without LLM diagnosis enrichment.
                </p>
              ) : (
                <div className="grid gap-3 md:grid-cols-2">
                  <div className="space-y-1.5">
                    <div className="flex items-center gap-1.5 text-[11px] font-semibold tracking-wider text-cyan-300 uppercase">
                      <Search className="h-3 w-3" />
                      Rewritten Queries ({item.rewrittenQueries.length})
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {item.rewrittenQueries.map((q, idx) => (
                        <span
                          key={idx}
                          className="rounded border border-slate-700 bg-slate-900 px-2 py-0.5 font-mono text-[11px] text-slate-200"
                        >
                          {q}
                        </span>
                      ))}
                    </div>
                  </div>

                  <div className="space-y-1.5">
                    <div className="flex items-center gap-1.5 text-[11px] font-semibold tracking-wider text-emerald-300 uppercase">
                      <FileSearch className="h-3 w-3" />
                      Chunks & Citation Guard ({item.retrievedChunkIds.length} chunks)
                    </div>
                    <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                      <span className="rounded border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-emerald-300">
                        <ShieldCheck className="mr-1 inline h-3 w-3" />
                        {item.validatedCitationsCount} verified citations
                      </span>
                      <span className="rounded border border-slate-700 bg-slate-900 px-2 py-0.5 text-slate-300">
                        {item.rejectedClaims.length} rejected uncited
                      </span>
                      <span className="rounded border border-slate-700 bg-slate-900 px-2 py-0.5 text-slate-300">
                        {item.injectionAttemptsDetected} injections blocked
                      </span>
                    </div>
                    {item.retrievedChunkIds.length > 0 && (
                      <div className="flex flex-wrap gap-1 pt-0.5">
                        {item.retrievedChunkIds.slice(0, 6).map((cid) => (
                          <code
                            key={cid}
                            className="rounded bg-slate-900 px-1.5 py-0.5 font-mono text-[10px] text-cyan-300"
                          >
                            {cid}
                          </code>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
