import { useEffect, useRef, useState } from 'react';
import { Code2, FileCode2, Info } from 'lucide-react';
import { api, ApiClientError } from '../api/client';
import type { EvidenceDto, ProjectFileContentResponse } from '../types/api';

export interface EvidenceFocusTarget {
  filePath: string;
  lineStart: number;
  lineEnd: number;
}

interface EvidenceViewerProps {
  projectId: string;
  evidence: EvidenceDto[];
  target: EvidenceFocusTarget | null;
  onSelectTarget: (target: EvidenceFocusTarget) => void;
}

export function EvidenceViewer({
  projectId,
  evidence,
  target,
  onSelectTarget,
}: EvidenceViewerProps) {
  const [cache, setCache] = useState<Record<string, ProjectFileContentResponse>>({});
  const [errors, setErrors] = useState<Record<string, string>>({});
  const fetchedKeysRef = useRef<Set<string>>(new Set());
  const codeScrollRef = useRef<HTMLDivElement | null>(null);
  const firstHighlightRef = useRef<HTMLDivElement | null>(null);

  const activeFilePath = target?.filePath ?? evidence[0]?.filePath ?? null;
  const activeStart = target?.lineStart ?? evidence[0]?.lineStart ?? 1;
  const activeEnd = target?.lineEnd ?? evidence[0]?.lineEnd ?? 1;
  const cacheKey = activeFilePath ? `${projectId}::${activeFilePath}` : null;
  const fileData = cacheKey ? cache[cacheKey] : undefined;
  const error = cacheKey ? errors[cacheKey] ?? null : null;
  const loading = Boolean(cacheKey && !fileData && !error);

  useEffect(() => {
    if (!activeFilePath || !cacheKey || fetchedKeysRef.current.has(cacheKey)) {
      return;
    }
    fetchedKeysRef.current.add(cacheKey);
    api
      .getProjectFileContent(projectId, activeFilePath)
      .then((res) => {
        setCache((prev) => ({ ...prev, [cacheKey]: res }));
      })
      .catch((err) => {
        const message = err instanceof ApiClientError ? err.message : 'Unable to load source file';
        setErrors((prev) => ({ ...prev, [cacheKey]: message }));
      });
  }, [projectId, activeFilePath, cacheKey]);

  useEffect(() => {
    const container = codeScrollRef.current;
    const targetLine = firstHighlightRef.current;
    if (container && targetLine) {
      const offset = targetLine.offsetTop - container.offsetTop - container.clientHeight / 3;
      container.scrollTop = Math.max(0, offset);
    }
  }, [activeFilePath, activeStart, fileData]);

  const matchingEvidence = evidence.find((ev) => ev.filePath === activeFilePath) ?? evidence[0] ?? null;

  return (
    <section className="rounded-2xl border border-slate-800 bg-slate-900/90">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 px-4 py-3">
        <div className="flex items-center gap-2">
          <FileCode2 className="h-4 w-4 text-cyan-400" />
          <h4 className="text-sm font-semibold text-white">Grounded Source Evidence</h4>
        </div>
        {activeFilePath && (
          <span className="rounded border border-amber-500/30 bg-amber-500/10 px-2 py-0.5 font-mono text-[11px] text-amber-200">
            {activeFilePath}:L{activeStart}–L{activeEnd}
          </span>
        )}
      </div>

      {evidence.length > 0 && (
        <div className="flex max-h-36 flex-wrap gap-2 overflow-y-auto border-b border-slate-800 bg-slate-950/60 px-4 py-2.5">
          {evidence.map((ev) => {
            const isSelected =
              activeFilePath === ev.filePath &&
              activeStart === ev.lineStart &&
              activeEnd === ev.lineEnd;
            return (
              <button
                key={ev.id}
                type="button"
                onClick={() =>
                  onSelectTarget({
                    filePath: ev.filePath,
                    lineStart: ev.lineStart,
                    lineEnd: ev.lineEnd,
                  })
                }
                className={`rounded-lg border px-2.5 py-1.5 text-left text-xs transition ${
                  isSelected
                    ? 'border-cyan-500/60 bg-cyan-500/15 text-cyan-100'
                    : 'border-slate-800 bg-slate-900 text-slate-300 hover:border-slate-700'
                }`}
              >
                <div className="flex items-center gap-1.5 font-semibold">
                  <span className="rounded bg-slate-800 px-1.5 py-0.2 text-[10px] uppercase text-cyan-300">
                    {ev.role}
                  </span>
                  <span>{ev.serviceName}</span>
                  <span className="font-mono text-[10px] text-slate-400">
                    L{ev.lineStart}–{ev.lineEnd}
                  </span>
                </div>
                <div className="mt-0.5 truncate font-mono text-[10px] text-slate-400">
                  {ev.filePath}
                </div>
              </button>
            );
          })}
        </div>
      )}

      {matchingEvidence && (
        <div className="flex items-start gap-2 border-b border-slate-800 bg-slate-950/30 px-4 py-2 text-xs text-slate-300">
          <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-cyan-400" />
          <span>
            <strong className="text-slate-200">{matchingEvidence.sourceKind}:</strong>{' '}
            {matchingEvidence.detail}
          </span>
        </div>
      )}

      <div ref={codeScrollRef} className="max-h-80 overflow-auto bg-slate-950 p-2 font-mono text-xs">
        {loading && (
          <div className="px-4 py-8 text-center text-slate-400">Loading source lines...</div>
        )}
        {!loading && error && (
          <div className="px-4 py-6 text-center text-rose-300">{error}</div>
        )}
        {!loading && !error && fileData && fileData.available && (
          <div className="min-w-max">
            {fileData.lines.map((line) => {
              const highlighted = line.lineNumber >= activeStart && line.lineNumber <= activeEnd;
              const isFirstHighlight = line.lineNumber === activeStart;
              return (
                <div
                  key={line.lineNumber}
                  ref={isFirstHighlight ? firstHighlightRef : undefined}
                  data-highlighted={highlighted ? 'true' : 'false'}
                  className={`flex items-start px-2 py-0.5 leading-5 ${
                    highlighted
                      ? 'border-l-2 border-amber-400 bg-amber-500/15 text-amber-50'
                      : 'border-l-2 border-transparent text-slate-300 hover:bg-slate-900/70'
                  }`}
                >
                  <span
                    className={`mr-4 w-10 shrink-0 select-none text-right ${
                      highlighted ? 'font-bold text-amber-300' : 'text-slate-600'
                    }`}
                  >
                    {line.lineNumber}
                  </span>
                  <pre className="whitespace-pre">{line.content || ' '}</pre>
                </div>
              );
            })}
          </div>
        )}
        {!loading && !error && (!fileData || !fileData.available) && (
          <div className="flex flex-col items-center justify-center px-6 py-8 text-center font-sans">
            <Code2 className="h-6 w-6 text-slate-600" />
            <p className="mt-2 text-xs font-medium text-slate-300">
              Source preview unavailable for this archive entry
            </p>
            <p className="mt-1 text-[11px] text-slate-500">
              Evidence anchor recorded at <code className="font-mono">{activeFilePath}</code> lines{' '}
              {activeStart}–{activeEnd}.
            </p>
          </div>
        )}
      </div>
    </section>
  );
}
