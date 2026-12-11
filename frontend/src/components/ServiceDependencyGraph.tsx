import { useMemo, useState } from 'react';
import { GitBranch, Network, Server } from 'lucide-react';
import type { DependencyDto, FindingSummaryDto, ServiceDto } from '../types/api';

interface ServiceDependencyGraphProps {
  services: ServiceDto[];
  dependencies: DependencyDto[];
  findings: FindingSummaryDto[];
}

export function ServiceDependencyGraph({
  services,
  dependencies,
  findings,
}: ServiceDependencyGraphProps) {
  const [selectedService, setSelectedService] = useState<string | null>(null);

  const findingCountByService = useMemo(() => {
    const counts: Record<string, { total: number; critical: number }> = {};
    for (const f of findings) {
      for (const svc of f.services) {
        const entry = (counts[svc] ??= { total: 0, critical: 0 });
        entry.total += 1;
        if (f.severity.toUpperCase() === 'CRITICAL') {
          entry.critical += 1;
        }
      }
    }
    return counts;
  }, [findings]);

  // Ensure any service referenced only in dependencies still appears as a node.
  const allNodes = useMemo(() => {
    const byName = new Map<string, ServiceDto>();
    for (const s of services) {
      byName.set(s.name, s);
    }
    for (const d of dependencies) {
      if (!byName.has(d.sourceService)) {
        byName.set(d.sourceService, {
          id: `virtual-${d.sourceService}`,
          name: d.sourceService,
          rootPath: d.sourceService,
          artifactId: d.sourceService,
          port: null,
          metadataJson: '{}',
        });
      }
      if (!byName.has(d.targetService)) {
        byName.set(d.targetService, {
          id: `virtual-${d.targetService}`,
          name: d.targetService,
          rootPath: d.targetService,
          artifactId: d.targetService,
          port: null,
          metadataJson: '{}',
        });
      }
    }
    return Array.from(byName.values());
  }, [services, dependencies]);

  const width = 760;
  const height = 270;

  const positions = useMemo(() => {
    const map = new Map<string, { x: number; y: number }>();
    const count = allNodes.length;
    if (count === 0) return map;
    if (count === 1) {
      map.set(allNodes[0].name, { x: width / 2, y: height / 2 });
      return map;
    }
    const marginX = 120;
    const stepX = (width - 2 * marginX) / Math.max(1, count - 1);
    allNodes.forEach((node, idx) => {
      const yOffset = count >= 3 && idx % 2 === 1 ? -28 : count >= 3 ? 24 : 0;
      map.set(node.name, {
        x: marginX + idx * stepX,
        y: height / 2 + yOffset,
      });
    });
    return map;
  }, [allNodes]);

  const filteredDeps = useMemo(() => {
    if (!selectedService) return dependencies;
    return dependencies.filter(
      (d) => d.sourceService === selectedService || d.targetService === selectedService
    );
  }, [dependencies, selectedService]);

  return (
    <section className="space-y-4 rounded-2xl border border-slate-800 bg-slate-900/90 p-5">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-3">
        <div className="flex items-center gap-2">
          <Network className="h-4 w-4 text-cyan-400" />
          <h3 className="text-sm font-semibold text-white">Service Dependency Graph</h3>
        </div>
        <div className="flex items-center gap-2 text-xs text-slate-400">
          <span>
            {allNodes.length} service{allNodes.length === 1 ? '' : 's'} · {dependencies.length} link
            {dependencies.length === 1 ? '' : 's'}
          </span>
          {selectedService && (
            <button
              type="button"
              onClick={() => setSelectedService(null)}
              className="rounded border border-cyan-500/40 bg-cyan-500/10 px-2 py-0.5 text-[11px] text-cyan-300 hover:bg-cyan-500/20"
            >
              Clear focus ({selectedService})
            </button>
          )}
        </div>
      </div>

      {allNodes.length === 0 ? (
        <div className="rounded-xl border border-dashed border-slate-800 p-8 text-center text-xs text-slate-400">
          Run semantic audit to discover microservices, Kafka producers/consumers, and API links.
        </div>
      ) : (
        <>
          <div className="overflow-x-auto rounded-xl border border-slate-800 bg-slate-950/80 p-3">
            <svg
              viewBox={`0 0 ${width} ${height}`}
              className="mx-auto h-64 w-full min-w-[540px]"
              role="img"
              aria-label="Service Dependency Graph"
            >
              <defs>
                <marker
                  id="na-arrow"
                  markerWidth="9"
                  markerHeight="9"
                  refX="8"
                  refY="3.5"
                  orient="auto"
                >
                  <polygon points="0 0, 9 3.5, 0 7" fill="#38bdf8" />
                </marker>
                <marker
                  id="na-arrow-alert"
                  markerWidth="9"
                  markerHeight="9"
                  refX="8"
                  refY="3.5"
                  orient="auto"
                >
                  <polygon points="0 0, 9 3.5, 0 7" fill="#f43f5e" />
                </marker>
              </defs>

              {dependencies.map((dep, idx) => {
                const src = positions.get(dep.sourceService);
                const dst = positions.get(dep.targetService);
                if (!src || !dst) return null;
                const dx = dst.x - src.x;
                const dy = dst.y - src.y;
                const dist = Math.hypot(dx, dy) || 1;
                const ux = dx / dist;
                const uy = dy / dist;
                const x1 = src.x + ux * 64;
                const y1 = src.y + uy * 26;
                const x2 = dst.x - ux * 68;
                const y2 = dst.y - uy * 28;
                const curveOffset = (idx % 2 === 0 ? -1 : 1) * (16 + Math.floor(idx / 2) * 18);
                const mx = (x1 + x2) / 2 - uy * curveOffset;
                const my = (y1 + y2) / 2 + ux * curveOffset;

                const isHighlighted =
                  !selectedService ||
                  dep.sourceService === selectedService ||
                  dep.targetService === selectedService;
                const hasFinding = findings.some(
                  (f) => f.topic === dep.channelName || f.eventName === dep.eventName
                );
                const stroke = hasFinding ? '#f43f5e' : '#38bdf8';

                return (
                  <g key={dep.id} opacity={isHighlighted ? 1 : 0.25}>
                    <path
                      d={`M ${x1} ${y1} Q ${mx} ${my} ${x2} ${y2}`}
                      fill="none"
                      stroke={stroke}
                      strokeWidth={hasFinding ? 2.2 : 1.7}
                      markerEnd={hasFinding ? 'url(#na-arrow-alert)' : 'url(#na-arrow)'}
                    />
                    <rect
                      x={mx - 62}
                      y={my - 11}
                      width={124}
                      height={20}
                      rx={6}
                      fill="#0f172a"
                      stroke={hasFinding ? '#f43f5e' : '#334155'}
                      strokeWidth={1}
                    />
                    <text
                      x={mx}
                      y={my + 2}
                      textAnchor="middle"
                      fontSize="10"
                      fontFamily="monospace"
                      fill={hasFinding ? '#fda4af' : '#bae6fd'}
                    >
                      {dep.channelName || dep.eventName || dep.dependencyType}
                    </text>
                  </g>
                );
              })}

              {allNodes.map((svc) => {
                const pos = positions.get(svc.name);
                if (!pos) return null;
                const stats = findingCountByService[svc.name] ?? { total: 0, critical: 0 };
                const active = selectedService === svc.name;
                const stroke =
                  stats.critical > 0
                    ? '#f43f5e'
                    : stats.total > 0
                      ? '#f59e0b'
                      : active
                        ? '#22d3ee'
                        : '#334155';

                return (
                  <g
                    key={svc.id}
                    transform={`translate(${pos.x}, ${pos.y})`}
                    onClick={() =>
                      setSelectedService((cur) => (cur === svc.name ? null : svc.name))
                    }
                    className="cursor-pointer"
                  >
                    <rect
                      x={-72}
                      y={-30}
                      width={144}
                      height={60}
                      rx={12}
                      fill={active ? '#0e7490' : '#0f172a'}
                      fillOpacity={active ? 0.35 : 0.95}
                      stroke={stroke}
                      strokeWidth={active ? 2.4 : 1.6}
                    />
                    <text
                      x={0}
                      y={-4}
                      textAnchor="middle"
                      fontSize="12"
                      fontWeight="600"
                      fill="#f8fafc"
                    >
                      {svc.name}
                    </text>
                    <text
                      x={0}
                      y={15}
                      textAnchor="middle"
                      fontSize="10"
                      fontFamily="monospace"
                      fill="#94a3b8"
                    >
                      {svc.port ? `:${svc.port}` : 'service'}{' '}
                      {stats.total > 0 ? `· ${stats.total} finding${stats.total > 1 ? 's' : ''}` : '· clean'}
                    </text>
                  </g>
                );
              })}
            </svg>
          </div>

          <div className="space-y-2">
            <div className="flex items-center gap-2 text-xs font-semibold text-slate-300">
              <GitBranch className="h-3.5 w-3.5 text-cyan-400" />
              Cross-Service Channels ({filteredDeps.length})
            </div>
            {filteredDeps.length === 0 ? (
              <div className="rounded-lg border border-slate-800 bg-slate-950/60 px-3 py-2 text-xs text-slate-400">
                No cross-service dependencies recorded for this selection.
              </div>
            ) : (
              <div className="grid gap-2 md:grid-cols-2">
                {filteredDeps.map((dep) => (
                  <div
                    key={dep.id}
                    className="flex items-center justify-between gap-2 rounded-xl border border-slate-800 bg-slate-950/70 px-3 py-2 text-xs"
                  >
                    <div className="min-w-0">
                      <div className="flex items-center gap-1.5 font-medium text-white">
                        <Server className="h-3 w-3 shrink-0 text-cyan-400" />
                        <span className="truncate">{dep.sourceService}</span>
                        <span className="text-slate-500">→</span>
                        <span className="truncate">{dep.targetService}</span>
                      </div>
                      <div className="mt-0.5 truncate font-mono text-[11px] text-cyan-300">
                        {dep.dependencyType}: {dep.channelName || 'direct'}{' '}
                        {dep.eventName ? `(${dep.eventName})` : ''}
                      </div>
                    </div>
                    {dep.evidenceFile && (
                      <span className="shrink-0 rounded border border-slate-700 px-1.5 py-0.5 font-mono text-[10px] text-slate-400">
                        L{dep.evidenceLineStart ?? 1}
                      </span>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        </>
      )}
    </section>
  );
}
