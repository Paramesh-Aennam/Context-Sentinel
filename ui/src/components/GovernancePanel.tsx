import { useState } from 'react';
import { BarChart3, Lock, Play, X } from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { AblationMetricsResponse, FDETuneResponse, UserRole } from '../types/api';

interface GovernancePanelProps {
  ablation: AblationMetricsResponse;
  userRole: UserRole;
  onClose: () => void;
  onRunTune: (notes: string) => Promise<FDETuneResponse>;
}

export function GovernancePanel({ ablation, userRole, onClose, onRunTune }: GovernancePanelProps) {
  const [tuneNotes, setTuneNotes] = useState('Incorporate latest Confirm/Dismiss analyst dispositions');
  const [isTuning, setIsTuning] = useState(false);
  const [tuneResult, setTuneResult] = useState<FDETuneResponse | null>(null);
  const [tuneError, setTuneError] = useState<string | null>(null);

  const canTune = userRole === 'risk_lead';

  const chartData = ablation.models.map((m) => ({
    model: m.model_name,
    precision: Number((m.precision_at_k * 100).toFixed(1)),
    recall: Number((m.recall * 100).toFixed(1)),
    fpr: Number((m.false_positive_rate * 100).toFixed(1)),
  }));

  const handleTune = async () => {
    setTuneError(null);
    setIsTuning(true);
    try {
      const res = await onRunTune(tuneNotes.trim());
      setTuneResult(res);
    } catch (err) {
      setTuneError(err instanceof Error ? err.message : 'FDE tuning failed.');
    } finally {
      setIsTuning(false);
    }
  };

  return (
    <div className="bg-slate-900 border-b border-indigo-700/50 px-4 py-4 shadow-xl">
      <div className="flex items-center justify-between mb-3">
        <div className="flex items-center gap-2">
          <BarChart3 className="w-4 h-4 text-cyan-400" />
          <h3 className="text-xs font-semibold uppercase tracking-wider text-cyan-300">
            Model &amp; Ablation Governance (K={ablation.k}) · Active {ablation.latest_model_run?.model_version || 'v1.0.0'}
          </h3>
        </div>
        <button
          type="button"
          onClick={onClose}
          className="inline-flex items-center gap-1 text-xs text-slate-400 hover:text-white"
        >
          <X className="w-4 h-4" /> Close
        </button>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* Ablation Metric Cards & Chart */}
        <div className="lg:col-span-7 space-y-3">
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
            {ablation.models.map((m) => (
              <div key={m.model_name} className="rounded-lg bg-slate-950 border border-slate-800 p-3 text-xs">
                <div className="font-semibold text-white mb-1.5">{m.model_name}</div>
                <div className="grid grid-cols-3 gap-1 font-mono">
                  <div>
                    <span className="text-[10px] text-slate-400 block">P@{m.k}</span>
                    <span className="text-cyan-300 font-bold">{(m.precision_at_k * 100).toFixed(0)}%</span>
                  </div>
                  <div>
                    <span className="text-[10px] text-slate-400 block">Recall</span>
                    <span className="text-emerald-300 font-bold">{(m.recall * 100).toFixed(0)}%</span>
                  </div>
                  <div>
                    <span className="text-[10px] text-slate-400 block">FPR</span>
                    <span className="text-amber-300 font-bold">{(m.false_positive_rate * 100).toFixed(1)}%</span>
                  </div>
                </div>
              </div>
            ))}
          </div>

          <div className="h-36 rounded-lg bg-slate-950 border border-slate-800 p-2">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={chartData} margin={{ top: 8, right: 12, left: -12, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                <XAxis dataKey="model" tick={{ fill: '#cbd5e1', fontSize: 10 }} stroke="#334155" />
                <YAxis unit="%" tick={{ fill: '#94a3b8', fontSize: 10 }} stroke="#334155" />
                <Tooltip
                  contentStyle={{
                    backgroundColor: '#0f172a',
                    borderColor: '#334155',
                    fontSize: '11px',
                    color: '#f1f5f9',
                  }}
                />
                <Legend wrapperStyle={{ fontSize: '10px' }} />
                <Bar dataKey="precision" name="Precision@4 (%)" fill="#22d3ee" radius={[3, 3, 0, 0]} />
                <Bar dataKey="recall" name="Recall (%)" fill="#10b981" radius={[3, 3, 0, 0]} />
                <Bar dataKey="fpr" name="FPR (%)" fill="#f59e0b" radius={[3, 3, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* FDE Feedback Tuning & Version History */}
        <div className="lg:col-span-5 flex flex-col gap-3">
          <div className="rounded-lg bg-slate-950 border border-slate-800 p-3 space-y-2.5">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-white">FDE Feedback Loop Tuning</span>
              {!canTune && (
                <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-mono bg-slate-800 text-slate-400 border border-slate-700">
                  <Lock className="w-3 h-3" /> Risk Lead Only
                </span>
              )}
            </div>

            <input
              type="text"
              value={tuneNotes}
              onChange={(e) => setTuneNotes(e.target.value)}
              disabled={!canTune || isTuning}
              placeholder="Tuning run notes..."
              className="w-full rounded bg-slate-900 border border-slate-700 px-2.5 py-1.5 text-xs text-slate-100 disabled:opacity-50"
            />

            <button
              type="button"
              onClick={handleTune}
              disabled={!canTune || isTuning}
              className="inline-flex items-center justify-center gap-1.5 w-full rounded bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 px-3 py-1.5 text-xs font-semibold text-white"
            >
              <Play className="w-3.5 h-3.5" />
              {isTuning ? 'Retraining & Auditing...' : 'Run FDE Feedback Tune (Confirm/Dismiss)'}
            </button>

            {tuneError && (
              <div className="text-xs text-rose-300 bg-rose-950/50 border border-rose-800/50 rounded px-2 py-1">
                {tuneError}
              </div>
            )}

            {tuneResult && (
              <div className="text-[11px] bg-emerald-950/40 border border-emerald-800/50 rounded p-2 text-emerald-200 space-y-0.5 font-mono">
                <div>
                  Promoted {tuneResult.previous_version} → {tuneResult.new_version} (Audit #{tuneResult.audit_log_id})
                </div>
                <div>
                  Feedback used: {tuneResult.feedback_counts.confirmed} confirmed, {tuneResult.feedback_counts.dismissed} dismissed
                </div>
                <div>
                  Tiers after: High={tuneResult.tier_counts_after.High}, Med={tuneResult.tier_counts_after.Medium}, Low={tuneResult.tier_counts_after.Low}
                </div>
                {tuneResult.holdout_metrics && (
                  <div className="text-cyan-300 pt-0.5">
                    Holdout ({tuneResult.holdout_metrics.holdout_case_count} unreviewed):{' '}
                    {tuneResult.holdout_metrics.models?.find((m) => m.model_name === 'Behavior + Graph')
                      ? `P@${tuneResult.holdout_metrics.models.find((m) => m.model_name === 'Behavior + Graph')?.k}=${(
                          (tuneResult.holdout_metrics.models.find((m) => m.model_name === 'Behavior + Graph')?.precision_at_k ?? 0) * 100
                        ).toFixed(0)}%`
                      : tuneResult.evaluation_note}
                  </div>
                )}
              </div>
            )}
          </div>

          <div className="rounded-lg bg-slate-950 border border-slate-800 p-2.5 text-[11px] max-h-24 overflow-y-auto">
            <div className="text-slate-400 font-semibold mb-1">Versioned Model Runs</div>
            {ablation.model_runs.map((run) => (
              <div key={run.id} className="flex items-center justify-between text-slate-300 py-0.5 font-mono">
                <span>
                  {run.model_version} ({run.run_type})
                </span>
                <span className="text-slate-500">by {run.triggered_by}</span>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
