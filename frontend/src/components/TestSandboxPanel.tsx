import { useState } from 'react';
import { CheckCircle2, FlaskConical, Lock, Play, ShieldAlert, Terminal } from 'lucide-react';
import type { GeneratedTestResponse } from '../types/api';

interface TestSandboxPanelProps {
  tests: GeneratedTestResponse[];
  generating: boolean;
  executingTestId: string | null;
  error: string | null;
  onGenerateTest: () => void;
  onExecuteTest: (testId: string) => void;
}

export function TestSandboxPanel({
  tests,
  generating,
  executingTestId,
  error,
  onGenerateTest,
  onExecuteTest,
}: TestSandboxPanelProps) {
  const [codeTab, setCodeTab] = useState<'junit' | 'contract'>('junit');
  const activeTest = tests[0] ?? null;

  return (
    <section className="space-y-4 rounded-2xl border border-slate-800 bg-slate-900/90 p-5">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-3">
        <div>
          <div className="flex items-center gap-2">
            <FlaskConical className="h-4 w-4 text-cyan-400" />
            <h4 className="text-sm font-semibold text-white">
              Generated Regression Test &amp; Docker Sandbox
            </h4>
          </div>
          <p className="mt-0.5 text-xs text-slate-400">
            Runs strictly inside a disposable, network-isolated container against a read-only
            copy.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={onGenerateTest}
            disabled={generating}
            className="inline-flex items-center gap-1.5 rounded-lg border border-cyan-500/50 bg-cyan-500/10 px-3 py-1.5 text-xs font-semibold text-cyan-200 transition hover:bg-cyan-500/20 disabled:opacity-50"
          >
            <FlaskConical className="h-3.5 w-3.5" />
            {generating ? 'Generating...' : activeTest ? 'Regenerate Test' : 'Generate Test'}
          </button>

          {activeTest && (
            <button
              type="button"
              onClick={() => onExecuteTest(activeTest.id)}
              disabled={executingTestId === activeTest.id}
              className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-500 px-3 py-1.5 text-xs font-semibold text-slate-950 transition hover:bg-emerald-400 disabled:opacity-50"
            >
              <Play className="h-3.5 w-3.5" />
              {executingTestId === activeTest.id ? 'Running in Sandbox...' : 'Execute in Sandbox'}
            </button>
          )}
        </div>
      </div>

      {error && (
        <div
          role="alert"
          className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-300"
        >
          {error}
        </div>
      )}

      {!activeTest ? (
        <div className="rounded-xl border border-dashed border-slate-800 bg-slate-950/60 px-6 py-8 text-center text-xs text-slate-400">
          Click <strong className="text-slate-200">Generate Test</strong> to synthesize a JUnit 5 +
          contract regression test for this finding.
        </div>
      ) : (
        <div className="space-y-4">
          <div className="overflow-hidden rounded-xl border border-slate-800 bg-slate-950">
            <div className="flex items-center justify-between border-b border-slate-800 bg-slate-900/70 px-3 py-2">
              <div className="flex gap-1.5">
                <button
                  type="button"
                  onClick={() => setCodeTab('junit')}
                  className={`rounded px-2.5 py-1 font-mono text-[11px] transition ${
                    codeTab === 'junit'
                      ? 'bg-cyan-500 text-slate-950 font-semibold'
                      : 'text-slate-400 hover:text-slate-200'
                  }`}
                >
                  {activeTest.junitFilename}
                </button>
                <button
                  type="button"
                  onClick={() => setCodeTab('contract')}
                  className={`rounded px-2.5 py-1 font-mono text-[11px] transition ${
                    codeTab === 'contract'
                      ? 'bg-cyan-500 text-slate-950 font-semibold'
                      : 'text-slate-400 hover:text-slate-200'
                  }`}
                >
                  {activeTest.contractTestFilename}
                </button>
              </div>
              <span className="font-mono text-[11px] text-slate-500">{activeTest.language}</span>
            </div>
            <pre className="max-h-64 overflow-auto p-3 font-mono text-xs leading-5 text-slate-200">
              {codeTab === 'junit' ? activeTest.junitCode : activeTest.contractTestCode}
            </pre>
          </div>

          {activeTest.executed && (
            <div
              className={`rounded-xl border p-4 ${
                activeTest.reproduced
                  ? 'border-emerald-500/40 bg-emerald-950/20'
                  : 'border-amber-500/40 bg-amber-950/20'
              }`}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2 text-xs font-semibold">
                  {activeTest.reproduced ? (
                    <>
                      <CheckCircle2 className="h-4 w-4 text-emerald-400" />
                      <span className="text-emerald-300">
                        VERIFIED — Mismatch Reproduced in Sandbox
                      </span>
                    </>
                  ) : (
                    <>
                      <ShieldAlert className="h-4 w-4 text-amber-400" />
                      <span className="text-amber-300">
                        SUSPECTED — Sandbox Test Did Not Reproduce Issue
                      </span>
                    </>
                  )}
                </div>
                <div className="flex items-center gap-3 font-mono text-[11px] text-slate-300">
                  <span>exit={activeTest.exitCode}</span>
                  <span>{activeTest.durationMs ?? 0}ms</span>
                  {activeTest.sandboxImage && <span>{activeTest.sandboxImage}</span>}
                </div>
              </div>

              {activeTest.dockerFlags.length > 0 && (
                <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
                  <span className="inline-flex items-center gap-1 text-[11px] text-slate-400">
                    <Lock className="h-3 w-3 text-cyan-400" />
                    Isolation:
                  </span>
                  {activeTest.dockerFlags.map((flag, idx) => (
                    <code
                      key={`${flag}-${idx}`}
                      className="rounded bg-slate-950/90 px-1.5 py-0.5 font-mono text-[10px] text-cyan-200"
                    >
                      {flag}
                    </code>
                  ))}
                </div>
              )}

              {(activeTest.stdout || activeTest.stderr) && (
                <div className="mt-3 rounded-lg border border-slate-800 bg-slate-950 p-3">
                  <div className="mb-1 flex items-center gap-1.5 text-[11px] font-semibold text-slate-400">
                    <Terminal className="h-3 w-3" />
                    Sandbox Output
                  </div>
                  <pre className="max-h-40 overflow-auto whitespace-pre-wrap font-mono text-[11px] text-slate-200">
                    {activeTest.stdout || activeTest.stderr}
                  </pre>
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </section>
  );
}
