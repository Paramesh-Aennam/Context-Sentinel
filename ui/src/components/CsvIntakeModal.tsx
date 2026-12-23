import { useMemo, useState, type ChangeEvent } from 'react';
import {
  AlertTriangle,
  Clock,
  FileSpreadsheet,
  Network,
  Play,
  RotateCcw,
  ShieldCheck,
  Upload,
  X,
} from 'lucide-react';
import { getSampleUnseenCsv, ingestCsvFile } from '../api/client';
import { InteractiveEntityGraph } from './InteractiveEntityGraph';
import type { CsvIngestResponse, IngestedCaseItem } from '../types/api';

interface CsvIntakeModalProps {
  token: string;
  onClose: () => void;
  onImportedToWorkbench?: (topCaseId: string | null, persistedIds: string[], filename: string) => Promise<void>;
}

function tierBadgeClass(tier: string): string {
  if (tier === 'High') return 'bg-rose-950/80 text-rose-300 border-rose-700/60';
  if (tier === 'Medium') return 'bg-amber-950/80 text-amber-300 border-amber-700/60';
  return 'bg-emerald-950/80 text-emerald-300 border-emerald-700/60';
}

function formatAmount(amount: number, currency = 'INR'): string {
  try {
    return new Intl.NumberFormat('en-IN', {
      style: 'currency',
      currency,
      maximumFractionDigits: 0,
    }).format(amount);
  } catch {
    return `${currency} ${amount.toLocaleString()}`;
  }
}

export function CsvIntakeModal({ token, onClose, onImportedToWorkbench }: CsvIntakeModalProps) {
  const [isLoading, setIsLoading] = useState(false);
  const [persistToDashboard, setPersistToDashboard] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [result, setResult] = useState<CsvIngestResponse | null>(null);
  const [selectedCaseId, setSelectedCaseId] = useState<string | null>(null);
  const [replayIndex, setReplayIndex] = useState<number | null>(null);

  const selectedCase: IngestedCaseItem | null = useMemo(() => {
    if (!result || result.cases.length === 0) return null;
    return result.cases.find((c) => c.case_id === selectedCaseId) || result.cases[0];
  }, [result, selectedCaseId]);

  const observedSteps = useMemo(() => {
    if (!selectedCase) return [] as { tsMs: number; iso: string }[];
    const seen = new Map<number, string>();
    for (const evt of selectedCase.timeline) {
      const ms = Date.parse(evt.observed_at);
      if (!Number.isNaN(ms) && !seen.has(ms)) {
        seen.set(ms, evt.observed_at);
      }
    }
    return Array.from(seen.entries())
      .sort((a, b) => a[0] - b[0])
      .map(([tsMs, iso]) => ({ tsMs, iso }));
  }, [selectedCase]);

  const activeReplayIdx =
    observedSteps.length === 0
      ? 0
      : Math.min(observedSteps.length - 1, Math.max(0, replayIndex ?? observedSteps.length - 1));
  const cutoffMs = observedSteps[activeReplayIdx]?.tsMs ?? Number.POSITIVE_INFINITY;
  const isReplaying = observedSteps.length > 1 && activeReplayIdx < observedSteps.length - 1;

  const visibleTimeline = useMemo(() => {
    if (!selectedCase) return [];
    return selectedCase.timeline.filter((e) => Date.parse(e.observed_at) <= cutoffMs);
  }, [selectedCase, cutoffMs]);

  const delayedHiddenCount = useMemo(() => {
    if (!selectedCase) return 0;
    return selectedCase.timeline.filter(
      (e) => Date.parse(e.event_time) <= cutoffMs && Date.parse(e.observed_at) > cutoffMs,
    ).length;
  }, [selectedCase, cutoffMs]);

  const handleScoreFile = async (file: File, persistOverride?: boolean) => {
    const shouldPersist = persistOverride ?? persistToDashboard;
    setErrorMsg(null);
    setIsLoading(true);
    try {
      const res = await ingestCsvFile(token, file, shouldPersist);
      if (shouldPersist && res.persisted_to_db && onImportedToWorkbench) {
        const persisted = res.persisted_case_ids ?? res.cases.map((c) => c.case_id);
        await onImportedToWorkbench(persisted[0] ?? null, persisted, res.filename);
        return;
      }
      setResult(res);
      setSelectedCaseId(res.cases[0]?.case_id ?? null);
      setReplayIndex(null);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to score CSV file.');
    } finally {
      setIsLoading(false);
    }
  };

  const handleFileChange = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    await handleScoreFile(file);
    e.target.value = '';
  };

  const handleLoadSample = async () => {
    setErrorMsg(null);
    setIsLoading(true);
    try {
      const csvText = await getSampleUnseenCsv(token);
      const sampleFile = new File([csvText], 'sample_unseen_ledger.csv', { type: 'text/csv' });
      const res = await ingestCsvFile(token, sampleFile, persistToDashboard);
      if (persistToDashboard && res.persisted_to_db && onImportedToWorkbench) {
        const persisted = res.persisted_case_ids ?? res.cases.map((c) => c.case_id);
        await onImportedToWorkbench(persisted[0] ?? null, persisted, res.filename);
        return;
      }
      setResult(res);
      setSelectedCaseId(res.cases[0]?.case_id ?? null);
      setReplayIndex(null);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to load sample CSV ledger.');
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-slate-950/80 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="w-full max-w-6xl max-h-[90vh] flex flex-col rounded-xl bg-slate-900 border border-indigo-700/60 shadow-2xl overflow-hidden">
        {/* Modal Header */}
        <div className="px-5 py-3.5 bg-slate-900/95 border-b border-slate-800 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <FileSpreadsheet className="w-5 h-5 text-cyan-400" />
            <div>
              <h2 className="text-sm font-semibold text-white">
                Unseen CSV Ledger Intake &amp; Delayed Observation Replay
              </h2>
              <p className="text-[11px] text-slate-400">
                Scores unseen Context Sentinel or IBM AML HI-Small CSVs and imports them directly into the 4-pane dashboard queue (or previews in-memory).
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md text-xs text-slate-300 hover:text-white bg-slate-800 hover:bg-slate-700 border border-slate-700"
          >
            <X className="w-4 h-4" /> Close
          </button>
        </div>

        {/* Upload Controls */}
        <div className="px-5 py-3 bg-slate-950/60 border-b border-slate-800 flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2.5">
            <label className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium bg-indigo-600 hover:bg-indigo-500 text-white cursor-pointer">
              <Upload className="w-3.5 h-3.5" />
              {isLoading ? 'Scoring...' : 'Upload CSV Ledger'}
              <input
                type="file"
                accept=".csv,text/csv"
                onChange={(e) => {
                  void handleFileChange(e);
                }}
                disabled={isLoading}
                className="hidden"
              />
            </label>

            <button
              type="button"
              onClick={() => {
                void handleLoadSample();
              }}
              disabled={isLoading}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium bg-cyan-950/80 hover:bg-cyan-900/80 text-cyan-300 border border-cyan-700/60 disabled:opacity-50"
            >
              <Play className="w-3.5 h-3.5" />
              Load &amp; Score Sample Unseen Ledger
            </button>

            <label className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-200 cursor-pointer select-none">
              <input
                type="checkbox"
                checked={persistToDashboard}
                onChange={(e) => setPersistToDashboard(e.target.checked)}
                className="accent-cyan-400"
              />
              <span>Import into main Workbench Queue</span>
            </label>
          </div>

          <div className="text-[11px] font-mono text-slate-400">
            Supports Canonical CSV &amp; IBM AML HI-Small (strips <span className="text-cyan-300">Is Laundering</span> before scoring)
          </div>
        </div>

        {errorMsg && (
          <div className="mx-5 mt-3 rounded-lg bg-rose-950/80 border border-rose-700/60 px-3 py-2 text-xs text-rose-200 flex items-center gap-2">
            <AlertTriangle className="w-4 h-4 shrink-0" />
            <span>{errorMsg}</span>
          </div>
        )}

        {/* Body */}
        <div className="flex-1 min-h-0 overflow-y-auto p-5 space-y-4">
          {!result ? (
            <div className="rounded-xl border border-dashed border-slate-700 bg-slate-950/40 p-8 text-center space-y-2">
              <FileSpreadsheet className="w-8 h-8 text-slate-500 mx-auto" />
              <p className="text-sm text-slate-200 font-medium">
                Upload an unseen bank CSV or click &ldquo;Load &amp; Score Sample Unseen Ledger&rdquo;
              </p>
              <p className="text-xs text-slate-400 max-w-xl mx-auto">
                The built-in sample injects two mule-ring customers sharing a new device &amp; exit IP with a +35 minute delayed ATM cashout (<code className="text-cyan-300">observed_at &gt; event_time</code>), plus one benign London traveler protected by a travel notice.
              </p>
            </div>
          ) : (
            <>
              {/* Summary Strip */}
              <div className="grid grid-cols-2 sm:grid-cols-5 gap-2.5">
                <div className="rounded-lg bg-slate-950/80 border border-slate-800 p-2.5">
                  <div className="text-[10px] uppercase text-slate-400">File &amp; Schema</div>
                  <div className="text-xs font-mono font-semibold text-white truncate mt-0.5">{result.filename}</div>
                  <div className="text-[10px] text-cyan-300">{result.detected_format}</div>
                </div>
                <div className="rounded-lg bg-slate-950/80 border border-slate-800 p-2.5">
                  <div className="text-[10px] uppercase text-slate-400">Rows / Customers</div>
                  <div className="text-sm font-mono font-bold text-white mt-0.5">
                    {result.total_rows} / {result.unique_customers}
                  </div>
                </div>
                <div className="rounded-lg bg-slate-950/80 border border-slate-800 p-2.5">
                  <div className="text-[10px] uppercase text-slate-400">Delayed Arrivals</div>
                  <div className="text-sm font-mono font-bold text-amber-300 mt-0.5">
                    {result.delayed_observation_events} events
                  </div>
                  <div className="text-[10px] text-slate-400">observed_at &gt; event_time</div>
                </div>
                <div className="rounded-lg bg-slate-950/80 border border-slate-800 p-2.5">
                  <div className="text-[10px] uppercase text-slate-400">Super-Nodes Pruned</div>
                  <div className="text-sm font-mono font-bold text-emerald-300 mt-0.5">
                    {result.super_nodes_pruned.length}
                  </div>
                  <div className="text-[10px] text-slate-400 truncate">
                    {result.super_nodes_pruned.join(', ') || 'None above threshold'}
                  </div>
                </div>
                <div className="rounded-lg bg-slate-950/80 border border-slate-800 p-2.5">
                  <div className="text-[10px] uppercase text-slate-400">Post-Hoc Label Check</div>
                  {result.eval_summary ? (
                    <>
                      <div className="text-sm font-mono font-bold text-cyan-300 mt-0.5">
                        {String(result.eval_summary.flagged_true_positives)} / {String(result.eval_summary.labeled_fraud_customers)} caught
                      </div>
                      <div className="text-[10px] text-slate-400">Labels stripped pre-score</div>
                    </>
                  ) : (
                    <div className="text-xs text-slate-400 mt-1">Unlabeled live cohort</div>
                  )}
                </div>
              </div>

              {/* Ranked Scored Cases + Selected Detail */}
              <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
                {/* Left: Scored Customers */}
                <div className="lg:col-span-5 space-y-2">
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                    Ranked Discovered Cases ({result.cases.length})
                  </h3>
                  {result.cases.map((item) => {
                    const active = selectedCase?.case_id === item.case_id;
                    return (
                      <button
                        key={item.case_id}
                        type="button"
                        onClick={() => {
                          setSelectedCaseId(item.case_id);
                          setReplayIndex(null);
                        }}
                        className={`w-full text-left rounded-lg border p-3 transition ${
                          active
                            ? 'bg-indigo-950/60 border-indigo-500'
                            : 'bg-slate-950/70 border-slate-800 hover:border-slate-700'
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-mono text-xs font-semibold text-white">{item.case_id}</span>
                          <span className={`px-2 py-0.5 rounded border text-[10px] font-semibold ${tierBadgeClass(item.risk_tier)}`}>
                            {item.risk_tier} · {item.risk_score.toFixed(1)}
                          </span>
                        </div>
                        <div className="mt-1 flex items-center justify-between text-[11px] text-slate-400 font-mono">
                          <span>
                            R {item.rule_score.toFixed(0)} · B {item.behavior_score.toFixed(0)} · G {item.graph_score.toFixed(0)}
                          </span>
                          <span>{item.event_count_48h} evts · {formatAmount(item.total_outbound_48h)}</span>
                        </div>
                        {item.pattern_tags.length > 0 && (
                          <div className="mt-1.5 flex flex-wrap gap-1">
                            {item.pattern_tags.slice(0, 3).map((tag) => (
                              <span
                                key={tag}
                                className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700 text-[10px] font-mono text-cyan-300"
                              >
                                {tag}
                              </span>
                            ))}
                          </div>
                        )}
                      </button>
                    );
                  })}
                </div>

                {/* Right: Selected Case SHAP Reasons, Copilot Summary & Observation Replay */}
                {selectedCase && (
                  <div className="lg:col-span-7 space-y-3">
                    {/* Top SHAP Reasons + Copilot */}
                    <div className="rounded-lg bg-slate-950/80 border border-slate-800 p-3.5 space-y-2.5">
                      <div className="flex items-center justify-between">
                        <div className="flex items-center gap-2">
                          <ShieldCheck className="w-4 h-4 text-indigo-400" />
                          <span className="text-xs font-semibold uppercase tracking-wider text-slate-200">
                            {selectedCase.case_id} · Grounded Explanations
                          </span>
                        </div>
                        <span className="text-[11px] font-mono text-slate-400">
                          Graph nodes: {selectedCase.subgraph.nodes.length} · edges: {selectedCase.subgraph.edges.length}
                        </span>
                      </div>

                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5">
                        {selectedCase.top_reasons.slice(0, 4).map((reason) => (
                          <div
                            key={reason.code}
                            className="rounded bg-slate-900/90 border border-slate-800 px-2.5 py-1.5 text-[11px] flex items-center justify-between gap-2"
                          >
                            <span className="text-slate-200 truncate">{reason.label}</span>
                            <span
                              className={`font-mono font-semibold shrink-0 ${
                                reason.contribution >= 0 ? 'text-rose-300' : 'text-emerald-300'
                              }`}
                            >
                              {reason.contribution >= 0 ? '+' : ''}
                              {reason.contribution.toFixed(1)}
                            </span>
                          </div>
                        ))}
                      </div>

                      <div className="rounded bg-slate-900/70 border border-slate-800/80 p-2.5 text-xs text-slate-300 leading-relaxed">
                        {selectedCase.copilot_summary.summary_text}
                      </div>
                    </div>

                    {/* Interactive Entity Graph */}
                    <div className="rounded-lg bg-slate-950/80 border border-slate-800 p-3.5 space-y-2">
                      <div className="flex items-center gap-2">
                        <Network className="w-3.5 h-3.5 text-cyan-400" />
                        <span className="text-xs font-semibold uppercase tracking-wider text-slate-200">
                          Entity Connection Graph (Draggable)
                        </span>
                      </div>
                      <InteractiveEntityGraph
                        graphKey={selectedCase.case_id}
                        subgraph={selectedCase.subgraph}
                        heightClass="h-48"
                      />
                    </div>

                    {/* Observation Time Replay Slider */}
                    <div className="rounded-lg bg-slate-950/80 border border-slate-800 p-3.5 space-y-2.5">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <Clock className="w-3.5 h-3.5 text-cyan-400" />
                          <span className="text-xs font-semibold uppercase tracking-wider text-slate-200">
                            Observation-Time Replay (observed_at)
                          </span>
                        </div>
                        <div className="flex items-center gap-2 text-[11px] font-mono">
                          <span className={isReplaying ? 'text-amber-300' : 'text-emerald-300'}>
                            {isReplaying ? 'REPLAY CUTOFF' : 'LIVE VISIBILITY'} · {visibleTimeline.length}/{selectedCase.timeline.length} arrived
                          </span>
                          {isReplaying && (
                            <button
                              type="button"
                              onClick={() => setReplayIndex(observedSteps.length - 1)}
                              className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-cyan-300 border border-slate-700 text-[10px]"
                            >
                              <RotateCcw className="w-2.5 h-2.5" /> Live
                            </button>
                          )}
                        </div>
                      </div>

                      {observedSteps.length > 1 && (
                        <div className="space-y-1">
                          <input
                            type="range"
                            min={0}
                            max={observedSteps.length - 1}
                            value={activeReplayIdx}
                            onChange={(e) => setReplayIndex(Number(e.target.value))}
                            className="w-full accent-cyan-400 cursor-pointer"
                          />
                          <div className="flex items-center justify-between text-[10px] font-mono text-slate-400">
                            <span>
                              Step {activeReplayIdx + 1}/{observedSteps.length}:{' '}
                              {new Date(observedSteps[activeReplayIdx].iso).toLocaleString('en-IN', {
                                month: 'short',
                                day: '2-digit',
                                hour: '2-digit',
                                minute: '2-digit',
                              })}
                            </span>
                            {delayedHiddenCount > 0 ? (
                              <span className="text-amber-300">
                                {delayedHiddenCount} event(s) already happened but not yet observed
                              </span>
                            ) : (
                              <span className="inline-flex items-center gap-1 text-slate-500">
                                <Network className="w-3 h-3" /> Drag slider left to simulate partner delay
                              </span>
                            )}
                          </div>
                        </div>
                      )}

                      <div className="max-h-56 overflow-y-auto space-y-1.5 pr-1">
                        {visibleTimeline.map((evt) => {
                          const lagMin = Math.round(
                            (Date.parse(evt.observed_at) - Date.parse(evt.event_time)) / 60_000,
                          );
                          return (
                            <div
                              key={evt.event_id}
                              className="rounded bg-slate-900/90 border border-slate-800 px-2.5 py-2 text-[11px] flex items-start justify-between gap-2"
                            >
                              <div className="space-y-0.5 min-w-0">
                                <div className="flex flex-wrap items-center gap-1.5">
                                  <span className="px-1.5 py-0.5 rounded bg-indigo-950 text-indigo-300 font-mono text-[10px]">
                                    {evt.relative_label}
                                  </span>
                                  <span className="font-semibold text-white">{evt.event_type}</span>
                                  <span className="text-slate-400 font-mono">
                                    [{evt.channel} · {evt.city}]
                                  </span>
                                  {lagMin >= 1 && (
                                    <span className="px-1.5 py-0.5 rounded bg-amber-950 text-amber-300 border border-amber-700/60 font-mono text-[10px]">
                                      DELAYED +{lagMin}m
                                    </span>
                                  )}
                                </div>
                                <div className="text-slate-400 font-mono truncate">
                                  {evt.counterparty_id ? `To: ${evt.counterparty_id}` : 'Session'}
                                  {evt.device_id ? ` · ${evt.device_id}` : ''}
                                  {evt.ip_id ? ` · ${evt.ip_id}` : ''}
                                </div>
                              </div>
                              <div className="text-right shrink-0 font-mono">
                                <div className="text-slate-100 font-semibold">
                                  {evt.amount > 0 ? formatAmount(evt.amount, evt.currency) : '—'}
                                </div>
                                <div className="text-[10px] text-slate-500">
                                  obs {new Date(evt.observed_at).toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' })}
                                </div>
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  </div>
                )}
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
