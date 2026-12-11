import { BrainCircuit, ExternalLink, ShieldAlert, Sparkles, Wrench } from 'lucide-react';
import type { CitationRef, ValidatedDiagnosis } from '../types/api';
import type { EvidenceFocusTarget } from './EvidenceViewer';

interface DiagnosisPanelProps {
  diagnosis: ValidatedDiagnosis | null;
  onJumpToCitation: (target: EvidenceFocusTarget) => void;
}

function CitationChips({
  citations,
  onJump,
}: {
  citations: CitationRef[];
  onJump: (target: EvidenceFocusTarget) => void;
}) {
  if (!citations || citations.length === 0) {
    return null;
  }
  return (
    <div className="mt-2 flex flex-wrap gap-1.5">
      {citations.map((cit, idx) => (
        <button
          key={`${cit.file_path}:${cit.line_start}:${idx}`}
          type="button"
          onClick={() =>
            onJump({
              filePath: cit.file_path,
              lineStart: cit.line_start,
              lineEnd: cit.line_end,
            })
          }
          className="inline-flex items-center gap-1 rounded border border-cyan-500/30 bg-cyan-500/10 px-2 py-0.5 font-mono text-[11px] text-cyan-200 transition hover:bg-cyan-500/20"
        >
          <span>
            {cit.file_path}:L{cit.line_start}–{cit.line_end}
          </span>
          <ExternalLink className="h-2.5 w-2.5" />
        </button>
      ))}
    </div>
  );
}

export function DiagnosisPanel({ diagnosis, onJumpToCitation }: DiagnosisPanelProps) {
  if (!diagnosis) {
    return (
      <section className="rounded-2xl border border-slate-800 bg-slate-900/90 p-5">
        <div className="flex items-center gap-2">
          <BrainCircuit className="h-4 w-4 text-slate-500" />
          <h4 className="text-sm font-semibold text-white">AI Investigation Diagnosis</h4>
        </div>
        <p className="mt-2 text-xs leading-relaxed text-slate-400">
          No LLM diagnosis is attached to this finding yet (deterministic semantic detection and
          evidence grounding remain available, and you can still generate and verify a sandbox
          regression test below).
        </p>
      </section>
    );
  }

  const d = diagnosis.diagnosis;
  const confidencePct = Math.round(d.confidence * 100);

  const sections = [
    { label: 'What Is Wrong', data: d.what },
    { label: 'Origin', data: d.origin },
    { label: 'Cross-Service Impact', data: d.impact },
    { label: 'Why Validation Missed It', data: d.why },
  ];

  return (
    <section className="space-y-4 rounded-2xl border border-slate-800 bg-slate-900/90 p-5">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-3">
        <div className="flex items-center gap-2">
          <Sparkles className="h-4 w-4 text-cyan-400" />
          <h4 className="text-sm font-semibold text-white">Grounded Gemini Investigation</h4>
        </div>
        <div className="flex items-center gap-3 text-xs">
          <span className="rounded border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-emerald-300">
            {diagnosis.validated_citations_count} verified citations
          </span>
          <span className="font-mono text-slate-300">Confidence: {confidencePct}%</span>
        </div>
      </div>

      <div className="grid gap-3 md:grid-cols-2">
        {sections.map((sec) => (
          <div
            key={sec.label}
            className="rounded-xl border border-slate-800 bg-slate-950/70 p-3.5"
          >
            <div className="text-[11px] font-semibold tracking-wider text-cyan-300 uppercase">
              {sec.label}
            </div>
            <p className="mt-1.5 text-xs leading-relaxed text-slate-200">{sec.data.claim}</p>
            <CitationChips citations={sec.data.citations} onJump={onJumpToCitation} />
          </div>
        ))}
      </div>

      <div className="rounded-xl border border-emerald-500/30 bg-emerald-950/20 p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 text-xs font-semibold text-emerald-300 uppercase">
            <Wrench className="h-3.5 w-3.5" />
            Suggested Remediation
          </div>
          {d.fix.requires_human_approval && (
            <span className="inline-flex items-center gap-1 rounded border border-amber-500/40 bg-amber-500/10 px-2 py-0.5 text-[11px] font-medium text-amber-200">
              <ShieldAlert className="h-3 w-3" />
              Human Approval Required — Suggested Fix Only
            </span>
          )}
        </div>
        <p className="mt-2 text-xs leading-relaxed text-slate-100">{d.fix.summary}</p>
        {d.fix.steps.length > 0 && (
          <ol className="mt-2 list-decimal space-y-1 pl-4 text-xs text-slate-300">
            {d.fix.steps.map((step, idx) => (
              <li key={idx}>{step}</li>
            ))}
          </ol>
        )}
        {d.fix.target_files.length > 0 && (
          <div className="mt-2 flex flex-wrap gap-1.5 text-[11px] text-slate-400">
            <span>Target files:</span>
            {d.fix.target_files.map((tf) => (
              <code key={tf} className="rounded bg-slate-950 px-1.5 py-0.5 font-mono text-slate-200">
                {tf}
              </code>
            ))}
          </div>
        )}
        <CitationChips citations={d.fix.citations} onJump={onJumpToCitation} />
      </div>
    </section>
  );
}
