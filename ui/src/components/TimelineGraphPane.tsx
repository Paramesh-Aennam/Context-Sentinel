import { useMemo, useState } from 'react';
import { ChevronLeft, ChevronRight, Clock, Filter, Network, RotateCcw } from 'lucide-react';
import { InteractiveEntityGraph } from './InteractiveEntityGraph';
import type { CaseDetailResponse } from '../types/api';

interface TimelineGraphPaneProps {
  detail: CaseDetailResponse | null;
}

function formatInr(amount: number): string {
  return new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    maximumFractionDigits: 0,
  }).format(amount);
}

export function TimelineGraphPane({ detail }: TimelineGraphPaneProps) {
  const [showFilteredHubs, setShowFilteredHubs] = useState(false);
  const [stepByCase, setStepByCase] = useState<Record<string, number>>({});

  const observedSteps = useMemo(() => {
    if (!detail) return [] as { tsMs: number; iso: string }[];
    const seen = new Map<number, string>();
    for (const evt of detail.timeline) {
      const ms = Date.parse(evt.observed_at);
      if (!Number.isNaN(ms) && !seen.has(ms)) {
        seen.set(ms, evt.observed_at);
      }
    }
    return Array.from(seen.entries())
      .sort((a, b) => a[0] - b[0])
      .map(([tsMs, iso]) => ({ tsMs, iso }));
  }, [detail]);

  const caseKey = detail?.case.case_id;
  const storedIdx = caseKey ? stepByCase[caseKey] : undefined;
  const activeStepIdx =
    observedSteps.length === 0
      ? 0
      : Math.min(observedSteps.length - 1, Math.max(0, storedIdx ?? observedSteps.length - 1));
  const cutoffMs = observedSteps[activeStepIdx]?.tsMs ?? Number.POSITIVE_INFINITY;
  const isReplaying = observedSteps.length > 1 && activeStepIdx < observedSteps.length - 1;

  const visibleTimeline = useMemo(() => {
    if (!detail) return [];
    return detail.timeline.filter((evt) => Date.parse(evt.observed_at) <= cutoffMs);
  }, [detail, cutoffMs]);

  const delayedPendingCount = useMemo(() => {
    if (!detail) return 0;
    return detail.timeline.filter(
      (evt) => Date.parse(evt.event_time) <= cutoffMs && Date.parse(evt.observed_at) > cutoffMs,
    ).length;
  }, [detail, cutoffMs]);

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

        <InteractiveEntityGraph graphKey={detail.case.case_id} subgraph={detail.subgraph} />
      </div>

      {/* Chronological Event Timeline */}
      <div className="rounded-xl bg-slate-900/90 border border-slate-800 p-4 flex-1">
        <div className="flex flex-wrap items-center justify-between gap-2 mb-2.5">
          <div className="flex items-center gap-2">
            <Clock className="w-3.5 h-3.5 text-indigo-400" />
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
              Chronological Event Timeline (Point-in-Time)
            </h3>
          </div>
          <span className="text-[11px] font-mono text-slate-400">
            {visibleTimeline.length}/{detail.timeline.length} arrived
          </span>
        </div>

        {observedSteps.length > 1 && (
          <div className="mb-3 rounded-lg bg-slate-950/80 border border-slate-800 px-3 py-2 space-y-1.5">
            <div className="flex flex-wrap items-center justify-between gap-2 text-[10px] font-mono">
              <span className={isReplaying ? 'text-amber-300 font-semibold' : 'text-cyan-300'}>
                {isReplaying ? 'OBSERVATION REPLAY CUTOFF' : 'LIVE TELEMETRY VISIBILITY'} (observed_at)
              </span>
              <div className="flex items-center gap-1">
                <button
                  type="button"
                  disabled={activeStepIdx <= 0}
                  onClick={() =>
                    setStepByCase((prev) => ({ ...prev, [detail.case.case_id]: Math.max(0, activeStepIdx - 1) }))
                  }
                  className="p-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 disabled:opacity-40"
                  title="Step backward"
                >
                  <ChevronLeft className="w-3 h-3" />
                </button>
                <button
                  type="button"
                  disabled={activeStepIdx >= observedSteps.length - 1}
                  onClick={() =>
                    setStepByCase((prev) => ({
                      ...prev,
                      [detail.case.case_id]: Math.min(observedSteps.length - 1, activeStepIdx + 1),
                    }))
                  }
                  className="p-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 disabled:opacity-40"
                  title="Step forward"
                >
                  <ChevronRight className="w-3 h-3" />
                </button>
                {isReplaying && (
                  <button
                    type="button"
                    onClick={() =>
                      setStepByCase((prev) => ({ ...prev, [detail.case.case_id]: observedSteps.length - 1 }))
                    }
                    className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-cyan-300 border border-slate-700"
                  >
                    <RotateCcw className="w-2.5 h-2.5" /> Live
                  </button>
                )}
              </div>
            </div>

            <input
              type="range"
              aria-label="Observation time replay"
              min={0}
              max={observedSteps.length - 1}
              value={activeStepIdx}
              onChange={(e) =>
                setStepByCase((prev) => ({ ...prev, [detail.case.case_id]: Number(e.target.value) }))
              }
              className="w-full accent-indigo-400 cursor-pointer"
            />

            <div className="flex flex-wrap items-center justify-between gap-2 text-[10px] font-mono text-slate-400">
              <span>
                Step {activeStepIdx + 1}/{observedSteps.length}:{' '}
                {new Date(observedSteps[activeStepIdx].iso).toLocaleString('en-IN', {
                  month: 'short',
                  day: '2-digit',
                  hour: '2-digit',
                  minute: '2-digit',
                })}
              </span>
              {delayedPendingCount > 0 && (
                <span className="text-amber-300">
                  {delayedPendingCount} occurred event(s) delayed / not yet observed
                </span>
              )}
            </div>
          </div>
        )}

        <div className="space-y-2">
          {visibleTimeline.map((evt) => {
            const lagMinutes = Math.round(
              (Date.parse(evt.observed_at) - Date.parse(evt.event_time)) / 60_000,
            );
            return (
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
                    {lagMinutes >= 1 && (
                      <span className="px-1.5 py-0.5 rounded font-mono text-[10px] bg-amber-950/80 text-amber-300 border border-amber-700/60">
                        DELAYED +{lagMinutes}m
                      </span>
                    )}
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
            );
          })}
        </div>
      </div>
    </section>
  );
}
