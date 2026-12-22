import { useMemo, useState } from 'react';
import { Clock, Filter, Network } from 'lucide-react';
import type { CaseDetailResponse, SubgraphNode } from '../types/api';

interface TimelineGraphPaneProps {
  detail: CaseDetailResponse | null;
}

interface PositionedNode extends SubgraphNode {
  x: number;
  y: number;
}

function nodeColor(node: SubgraphNode): { fill: string; stroke: string; text: string } {
  if (node.is_flagged) {
    return { fill: '#4c0519', stroke: '#f43f5e', text: '#fecdd3' };
  }
  if (node.is_target) {
    return { fill: '#1e1b4b', stroke: '#818cf8', text: '#e0e7ff' };
  }
  if (node.node_type === 'device' || node.node_type === 'ip') {
    return node.degree >= 2
      ? { fill: '#451a03', stroke: '#f59e0b', text: '#fde68a' }
      : { fill: '#0f172a', stroke: '#38bdf8', text: '#bae6fd' };
  }
  if (node.node_type === 'counterparty') {
    return { fill: '#042f2e', stroke: '#2dd4bf', text: '#ccfbf1' };
  }
  return { fill: '#1e293b', stroke: '#64748b', text: '#cbd5e1' };
}

function formatInr(amount: number): string {
  return new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    maximumFractionDigits: 0,
  }).format(amount);
}

export function TimelineGraphPane({ detail }: TimelineGraphPaneProps) {
  const [selectedNode, setSelectedNode] = useState<SubgraphNode | null>(null);
  const [showFilteredHubs, setShowFilteredHubs] = useState(false);

  const layout = useMemo(() => {
    if (!detail) return { nodes: [] as PositionedNode[], edges: [] as { x1: number; y1: number; x2: number; y2: number; relation: string; flagged: boolean }[] };
    const nodes = detail.subgraph.nodes;
    const edges = detail.subgraph.edges;

    const width = 560;
    const height = 270;
    const cx = width / 2;
    const cy = height / 2;

    const targets = nodes.filter((n) => n.is_target);
    const directInfra = nodes.filter((n) => !n.is_target && (n.node_type === 'device' || n.node_type === 'ip'));
    const counterparties = nodes.filter((n) => !n.is_target && n.node_type === 'counterparty');
    const peers = nodes.filter((n) => !n.is_target && (n.node_type === 'customer' || n.node_type === 'account'));

    const positioned: Record<string, PositionedNode> = {};

    targets.forEach((n, idx) => {
      positioned[n.id] = {
        ...n,
        x: cx - 35 + idx * 70,
        y: cy,
      };
    });

    const placeArc = (items: SubgraphNode[], radiusX: number, radiusY: number, startAngle: number, endAngle: number) => {
      const count = items.length;
      items.forEach((n, idx) => {
        const t = count === 1 ? 0.5 : idx / (count - 1);
        const angle = startAngle + t * (endAngle - startAngle);
        positioned[n.id] = {
          ...n,
          x: cx + Math.cos(angle) * radiusX,
          y: cy + Math.sin(angle) * radiusY,
        };
      });
    };

    placeArc(directInfra, 135, 95, -Math.PI * 0.85, -Math.PI * 0.15);
    placeArc(counterparties, 175, 95, Math.PI * 0.15, Math.PI * 0.85);
    placeArc(peers, 235, 108, -Math.PI * 0.92, Math.PI * 0.92);

    // Fallback for any remaining nodes
    nodes.forEach((n, idx) => {
      if (!positioned[n.id]) {
        const angle = (idx / Math.max(nodes.length, 1)) * Math.PI * 2;
        positioned[n.id] = { ...n, x: cx + Math.cos(angle) * 190, y: cy + Math.sin(angle) * 100 };
      }
    });

    const mappedEdges = edges
      .filter((e) => positioned[e.source] && positioned[e.target])
      .map((e) => ({
        x1: positioned[e.source].x,
        y1: positioned[e.source].y,
        x2: positioned[e.target].x,
        y2: positioned[e.target].y,
        relation: e.relation,
        flagged: positioned[e.source].is_flagged || positioned[e.target].is_flagged,
      }));

    return {
      nodes: Object.values(positioned),
      edges: mappedEdges,
    };
  }, [detail]);

  if (!detail) {
    return (
      <section className="p-5 flex items-center justify-center h-full text-xs text-slate-500 border-r border-slate-800">
        Timeline and entity graph will render here.
      </section>
    );
  }

  const filteredHubs = detail.subgraph.filtered_super_nodes || [];

  return (
    <section className="flex flex-col h-full overflow-y-auto p-4 space-y-4 border-r border-slate-800 bg-slate-950/40">
      {/* Interactive Relationship Graph */}
      <div className="rounded-xl bg-slate-900/90 border border-slate-800 p-4">
        <div className="flex items-center justify-between gap-2 mb-2">
          <div className="flex items-center gap-2">
            <Network className="w-3.5 h-3.5 text-cyan-400" />
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
              Entity Relationship Graph (Super-Node Filtered)
            </h3>
          </div>
          <button
            type="button"
            onClick={() => setShowFilteredHubs((v) => !v)}
            className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-mono bg-slate-800 hover:bg-slate-700 text-slate-300 border border-slate-700"
          >
            <Filter className="w-3 h-3 text-amber-400" />
            {filteredHubs.length} hubs pruned (&gt;15 deg)
          </button>
        </div>

        {showFilteredHubs && filteredHubs.length > 0 && (
          <div className="mb-2.5 rounded-lg bg-slate-950/80 border border-slate-800 p-2.5 text-[11px] space-y-1">
            <div className="text-amber-300 font-semibold">Filtered Benign Super-Nodes (excluded from path traversal):</div>
            <div className="flex flex-wrap gap-1.5">
              {filteredHubs.map((hub) => (
                <span
                  key={hub.id}
                  className="px-1.5 py-0.5 rounded font-mono bg-slate-900 text-slate-300 border border-slate-700"
                >
                  {hub.id} ({hub.node_type}, deg={hub.raw_degree})
                </span>
              ))}
            </div>
          </div>
        )}

        <div className="rounded-lg bg-slate-950 border border-slate-800/90 overflow-hidden">
          <svg viewBox="0 0 560 270" className="w-full h-64 select-none">
            {layout.edges.map((edge, idx) => (
              <line
                key={idx}
                x1={edge.x1}
                y1={edge.y1}
                x2={edge.x2}
                y2={edge.y2}
                stroke={edge.flagged ? '#f43f5e' : '#334155'}
                strokeWidth={edge.flagged ? 1.8 : 1.1}
                strokeDasharray={edge.relation === 'owns_account' ? '3 2' : undefined}
                opacity={0.85}
              />
            ))}

            {layout.nodes.map((node) => {
              const palette = nodeColor(node);
              const isSelected = selectedNode?.id === node.id;
              const radius = node.is_target ? 15 : node.is_flagged ? 14 : 11;
              return (
                <g
                  key={node.id}
                  transform={`translate(${node.x}, ${node.y})`}
                  onClick={() => setSelectedNode(node)}
                  className="cursor-pointer"
                >
                  {node.is_flagged && (
                    <circle r={radius + 4} fill="none" stroke="#f43f5e" strokeWidth={1.2} strokeDasharray="2 2" />
                  )}
                  <circle
                    r={radius}
                    fill={palette.fill}
                    stroke={isSelected ? '#ffffff' : palette.stroke}
                    strokeWidth={isSelected ? 2.2 : 1.6}
                  />
                  <text
                    y={radius + 11}
                    textAnchor="middle"
                    fill={palette.text}
                    fontSize={8.5}
                    fontFamily="monospace"
                  >
                    {node.id}
                  </text>
                </g>
              );
            })}
          </svg>
        </div>

        <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-400">
          <div className="flex flex-wrap items-center gap-3">
            <span className="inline-flex items-center gap-1"><span className="w-2.5 h-2.5 rounded-full bg-indigo-500 inline-block" /> Target</span>
            <span className="inline-flex items-center gap-1"><span className="w-2.5 h-2.5 rounded-full bg-rose-500 inline-block" /> Flagged</span>
            <span className="inline-flex items-center gap-1"><span className="w-2.5 h-2.5 rounded-full bg-amber-500 inline-block" /> Shared Dev/IP</span>
            <span className="inline-flex items-center gap-1"><span className="w-2.5 h-2.5 rounded-full bg-teal-400 inline-block" /> Counterparty</span>
          </div>
          {selectedNode && (
            <span className="font-mono text-cyan-300">
              {selectedNode.node_type}: {selectedNode.label} (deg={selectedNode.degree})
            </span>
          )}
        </div>
      </div>

      {/* Chronological Event Timeline */}
      <div className="rounded-xl bg-slate-900/90 border border-slate-800 p-4 flex-1">
        <div className="flex items-center justify-between mb-3">
          <div className="flex items-center gap-2">
            <Clock className="w-3.5 h-3.5 text-indigo-400" />
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
              Chronological Event Timeline (Point-in-Time)
            </h3>
          </div>
          <span className="text-[11px] font-mono text-slate-400">{detail.timeline.length} events</span>
        </div>

        <div className="space-y-2">
          {detail.timeline.map((evt) => (
            <div
              key={evt.event_id}
              className="rounded-lg bg-slate-950/70 border border-slate-800/90 p-2.5 text-xs flex items-start justify-between gap-3"
            >
              <div className="min-w-0 space-y-1">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="px-1.5 py-0.5 rounded font-mono text-[10px] bg-indigo-950/80 text-indigo-300 border border-indigo-800/60">
                    {evt.relative_label}
                  </span>
                  <span className="font-semibold text-white">{evt.event_type}</span>
                  <span className="text-slate-400 font-mono text-[11px]">
                    [{evt.channel} · {evt.city}, {evt.country_code}]
                  </span>
                </div>

                <div className="text-[11px] text-slate-400 truncate">
                  {evt.counterparty_name ? `To: ${evt.counterparty_name} (${evt.counterparty_id})` : 'Session telemetry'}
                  {evt.device_id ? ` · ${evt.device_id}` : ''}
                  {evt.ip_id ? ` · ${evt.ip_id}` : ''}
                </div>

                <div className="flex flex-wrap gap-1">
                  {evt.is_new_device && (
                    <span className="px-1.5 py-0.5 rounded text-[10px] font-mono bg-amber-950/80 text-amber-300 border border-amber-700/60">
                      NEW DEVICE
                    </span>
                  )}
                  {evt.is_new_ip && (
                    <span className="px-1.5 py-0.5 rounded text-[10px] font-mono bg-amber-950/80 text-amber-300 border border-amber-700/60">
                      NEW IP
                    </span>
                  )}
                  {evt.is_vpn && (
                    <span className="px-1.5 py-0.5 rounded text-[10px] font-mono bg-rose-950/80 text-rose-300 border border-rose-700/60">
                      VPN / EXIT
                    </span>
                  )}
                  {evt.event_type === 'travel_notice' && (
                    <span className="px-1.5 py-0.5 rounded text-[10px] font-mono bg-emerald-950/80 text-emerald-300 border border-emerald-700/60">
                      TRAVEL NOTICE
                    </span>
                  )}
                  {evt.event_type === 'password_reset' && (
                    <span className="px-1.5 py-0.5 rounded text-[10px] font-mono bg-rose-950/80 text-rose-300 border border-rose-700/60">
                      PWD RESET
                    </span>
                  )}
                </div>
              </div>

              <div className="text-right shrink-0">
                <div className="font-mono font-semibold text-slate-100">
                  {evt.amount > 0 ? formatInr(evt.amount) : '—'}
                </div>
                <div className="text-[10px] font-mono text-slate-500 mt-0.5">
                  {new Date(evt.event_time).toLocaleString('en-IN', {
                    month: 'short',
                    day: '2-digit',
                    hour: '2-digit',
                    minute: '2-digit',
                  })}
                </div>
              </div>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}
