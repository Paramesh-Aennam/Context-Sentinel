import { useState } from 'react';
import { Eye, EyeOff, Lock, Sparkles } from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { CaseDetailResponse, RevealPIIResponse, UserRole } from '../types/api';

interface CaseOverviewPaneProps {
  detail: CaseDetailResponse | null;
  userRole: UserRole;
  revealedPii: RevealPIIResponse | null;
  piiError: string | null;
  isRevealingPii: boolean;
  onRevealPii: () => Promise<void>;
  onHidePii: () => void;
}

function formatInr(amount: number): string {
  return new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    maximumFractionDigits: 0,
  }).format(amount);
}

export function CaseOverviewPane({
  detail,
  userRole,
  revealedPii,
  piiError,
  isRevealingPii,
  onRevealPii,
  onHidePii,
}: CaseOverviewPaneProps) {
  const [revealReason, setRevealReason] = useState('Investigator verification');

  if (!detail) {
    return (
      <section className="p-5 flex items-center justify-center h-full text-xs text-slate-500">
        Select a case from the alert queue to inspect scores, SHAP reasons, and evidence.
      </section>
    );
  }

  const c = detail.case;
  const fv = detail.feature_vector;
  const canRevealPii = userRole === 'investigator' || userRole === 'risk_lead';

  const shapChartData = [...c.top_reasons]
    .reverse()
    .map((r) => ({
      name: r.code,
      label: r.label,
      contribution: Number(r.contribution.toFixed(3)),
      value: r.value,
      category: r.category,
    }));

  const copilot = detail.copilot_summary;

  return (
    <section className="flex flex-col h-full overflow-y-auto p-4 space-y-4 border-r border-slate-800 bg-slate-950/60">
      {/* Case Header */}
      <div className="rounded-xl bg-slate-900/90 border border-slate-800 p-4">
        <div className="flex flex-wrap items-start justify-between gap-3 mb-3">
          <div>
            <div className="flex items-center gap-2">
              <h2 className="text-base font-bold font-mono text-white">{c.case_id}</h2>
              <span className="px-2 py-0.5 rounded text-[11px] font-mono bg-slate-800 text-slate-300 border border-slate-700">
                {c.segment}
              </span>
              <span className="px-2 py-0.5 rounded text-[11px] font-mono bg-indigo-950/60 text-indigo-300 border border-indigo-800/60">
                {c.model_version}
              </span>
            </div>
            <p className="text-xs text-slate-400 mt-1">
              {c.customer_id} · {c.home_city} · 48h Window: {c.event_count_48h} events · Outbound {formatInr(c.total_outbound_48h)}
            </p>
          </div>

          <div className="text-right">
            <div className="text-[11px] uppercase tracking-wider text-slate-400">Sentinel Risk</div>
            <div
              className={`text-2xl font-bold font-mono ${
                c.risk_tier === 'High'
                  ? 'text-rose-400'
                  : c.risk_tier === 'Medium'
                    ? 'text-amber-400'
                    : 'text-emerald-400'
              }`}
            >
              {c.risk_score.toFixed(1)}
              <span className="text-xs ml-1.5 font-sans uppercase">{c.risk_tier}</span>
            </div>
          </div>
        </div>

        {/* 5-Score Comparison Strip */}
        <div className="grid grid-cols-5 gap-1.5 pt-3 border-t border-slate-800/80 text-center">
          <div className="rounded bg-slate-950/70 p-1.5 border border-slate-800/80 min-w-0">
            <div className="text-[10px] text-slate-400 truncate" title="Behavior + Graph Fusion">Fusion</div>
            <div className="text-xs font-mono font-bold text-indigo-300">{c.risk_score.toFixed(1)}</div>
          </div>
          <div className="rounded bg-slate-950/70 p-1.5 border border-slate-800/80 min-w-0">
            <div className="text-[10px] text-slate-400 truncate" title="Behavior-Only">Behavior</div>
            <div className="text-xs font-mono font-semibold text-slate-200">{c.behavior_score.toFixed(1)}</div>
          </div>
          <div className="rounded bg-slate-950/70 p-1.5 border border-slate-800/80 min-w-0">
            <div className="text-[10px] text-slate-400 truncate" title="Graph Signal">Graph</div>
            <div className="text-xs font-mono font-semibold text-cyan-300">{c.graph_score.toFixed(1)}</div>
          </div>
          <div className="rounded bg-slate-950/70 p-1.5 border border-slate-800/80 min-w-0">
            <div className="text-[10px] text-slate-400 truncate" title="IsolationForest">IsoForest</div>
            <div className="text-xs font-mono font-semibold text-slate-200">{c.isolation_score.toFixed(1)}</div>
          </div>
          <div className="rounded bg-slate-950/70 p-1.5 border border-slate-800/80 min-w-0">
            <div className="text-[10px] text-slate-400 truncate" title="Static Rules Baseline">Rules</div>
            <div className="text-xs font-mono font-semibold text-amber-300">{c.rule_score.toFixed(1)}</div>
          </div>
        </div>
      </div>

      {/* PII Protection & Authorized Reveal */}
      <div className="rounded-xl bg-slate-900/90 border border-slate-800 p-4">
        <div className="flex items-center justify-between gap-2 mb-2.5">
          <div className="flex items-center gap-2">
            <Lock className="w-3.5 h-3.5 text-amber-400" />
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
              Customer Identity {revealedPii ? '(Unmasked · Audited)' : '(Masked by Default)'}
            </h3>
          </div>
          {revealedPii ? (
            <button
              type="button"
              onClick={onHidePii}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded text-xs font-medium bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700"
            >
              <EyeOff className="w-3.5 h-3.5" /> Re-mask
            </button>
          ) : canRevealPii ? (
            <button
              type="button"
              onClick={onRevealPii}
              disabled={isRevealingPii}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded text-xs font-medium bg-indigo-600 hover:bg-indigo-500 disabled:opacity-60 text-white"
            >
              <Eye className="w-3.5 h-3.5" /> {isRevealingPii ? 'Logging...' : 'Reveal PII'}
            </button>
          ) : (
            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] bg-slate-800 text-slate-400 border border-slate-700">
              <Lock className="w-3 h-3" /> Investigator / Risk Lead Only
            </span>
          )}
        </div>

        {piiError && (
          <div className="mb-2 text-xs text-rose-300 bg-rose-950/50 border border-rose-800/60 rounded px-2.5 py-1.5">
            {piiError}
          </div>
        )}

        {revealedPii ? (
          <div className="grid grid-cols-2 gap-3 text-xs bg-amber-950/30 border border-amber-800/50 rounded-lg p-3">
            <div className="min-w-0">
              <span className="text-slate-400 block text-[10px]">Full Name</span>
              <span className="font-semibold text-white truncate block">{revealedPii.full_name}</span>
            </div>
            <div className="min-w-0">
              <span className="text-slate-400 block text-[10px]">Account Number</span>
              <span className="font-mono text-white truncate block">{revealedPii.account_number_full}</span>
            </div>
            <div className="min-w-0">
              <span className="text-slate-400 block text-[10px]">Email</span>
              <span className="font-mono text-slate-200 truncate block" title={revealedPii.email}>{revealedPii.email}</span>
            </div>
            <div className="min-w-0">
              <span className="text-slate-400 block text-[10px]">Phone (Audit #{revealedPii.audit_log_id})</span>
              <span className="font-mono text-slate-200 truncate block">{revealedPii.phone}</span>
            </div>
          </div>
        ) : (
          <div className="grid grid-cols-3 gap-2 text-xs bg-slate-950/60 border border-slate-800/70 rounded-lg p-3">
            <div className="min-w-0">
              <span className="text-slate-500 block text-[10px]">Name</span>
              <span className="font-mono text-slate-200 truncate block">{c.customer_name_masked}</span>
            </div>
            <div className="min-w-0">
              <span className="text-slate-500 block text-[10px]">Email</span>
              <span className="font-mono text-slate-200 truncate block">{c.customer_email_masked}</span>
            </div>
            <div className="min-w-0">
              <span className="text-slate-500 block text-[10px]">Account</span>
              <span className="font-mono text-slate-200 truncate block">{c.account_number_masked}</span>
            </div>
          </div>
        )}
        <input
          type="hidden"
          value={revealReason}
          onChange={(e) => setRevealReason(e.target.value)}
        />
      </div>

      {/* Grounded Case Summary (Copilot when available, or deterministic signal summary) */}
      <div className="rounded-xl bg-slate-900/90 border border-slate-800 p-4">
        <div className="flex items-center justify-between gap-2 mb-2">
          <div className="flex items-center gap-2">
            <Sparkles className="w-3.5 h-3.5 text-cyan-400" />
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
              {copilot ? 'Read-Only Grounded Copilot Summary' : 'Point-in-Time Behavioral & Context Summary'}
            </h3>
          </div>
          {copilot && (
            <span className="px-2 py-0.5 rounded text-[10px] font-mono bg-cyan-950/60 text-cyan-300 border border-cyan-800/60">
              {copilot.provider} · {copilot.trace_id} · {copilot.scores_immutable_verified ? 'SCORES LOCKED' : 'VERIFY'}
            </span>
          )}
        </div>

        {copilot ? (
          <div className="space-y-2.5 text-xs text-slate-200">
            <p className="leading-relaxed text-slate-200">{copilot.summary_text}</p>
            {copilot.key_observations.length > 0 && (
              <ul className="list-disc pl-4 space-y-1 text-slate-300">
                {copilot.key_observations.map((obs, i) => (
                  <li key={i}>{obs}</li>
                ))}
              </ul>
            )}
            {copilot.recommended_checks.length > 0 && (
              <div className="rounded bg-slate-950/70 border border-slate-800 p-2 text-slate-300">
                <span className="font-semibold text-indigo-300 block mb-0.5">Advisory Checks:</span>
                <ul className="list-disc pl-4 space-y-0.5">
                  {copilot.recommended_checks.map((chk, i) => (
                    <li key={i}>{chk}</li>
                  ))}
                </ul>
              </div>
            )}
            {copilot.counter_evidence.length > 0 && (
              <div className="rounded bg-emerald-950/40 border border-emerald-800/50 p-2 text-emerald-200">
                <span className="font-semibold">Mitigating Context: </span>
                {copilot.counter_evidence.join(' ')}
              </div>
            )}
            <div className="flex flex-wrap gap-1.5 pt-1">
              {copilot.citations.map((cit) => (
                <span
                  key={cit.evidence_id}
                  title={cit.excerpt}
                  className="px-1.5 py-0.5 rounded text-[10px] font-mono bg-slate-800 text-cyan-300 border border-slate-700"
                >
                  [{cit.evidence_id}] {cit.evidence_type}
                </span>
              ))}
            </div>
          </div>
        ) : (
          <div className="grid grid-cols-2 sm:grid-cols-3 gap-2 text-xs">
            <div className="rounded bg-slate-950/60 border border-slate-800 p-2">
              <span className="text-[10px] text-slate-400 block">Median / MAD Baseline</span>
              <span className="font-mono text-slate-200">
                {formatInr(Number(fv.baseline_median_amount || 0))} ± {formatInr(Number(fv.baseline_mad_amount || 0))}
              </span>
            </div>
            <div className="rounded bg-slate-950/60 border border-slate-800 p-2">
              <span className="text-[10px] text-slate-400 block">Max Spend Z-Score</span>
              <span className="font-mono text-slate-200">{Number(fv.max_amount_zscore || 0).toFixed(2)}σ</span>
            </div>
            <div className="rounded bg-slate-950/60 border border-slate-800 p-2">
              <span className="text-[10px] text-slate-400 block">Shared Device / IP</span>
              <span className="font-mono text-slate-200">
                {String(fv.shared_device_account_count ?? 1)} accts / {String(fv.shared_ip_account_count ?? 1)} accts
              </span>
            </div>
            <div className="rounded bg-slate-950/60 border border-slate-800 p-2">
              <span className="text-[10px] text-slate-400 block">Hops to Flagged</span>
              <span className="font-mono text-slate-200">
                {Number(fv.hops_to_flagged ?? 99) >= 99 ? 'None' : `${fv.hops_to_flagged} hop(s)`}
              </span>
            </div>
            <div className="rounded bg-slate-950/60 border border-slate-800 p-2">
              <span className="text-[10px] text-slate-400 block">Travel Notice Active</span>
              <span className="font-mono text-slate-200">
                {Number(fv.has_active_travel_notice || 0) === 1 ? 'Yes (Verified)' : 'No'}
              </span>
            </div>
            <div className="rounded bg-slate-950/60 border border-slate-800 p-2">
              <span className="text-[10px] text-slate-400 block">Cold-Start Fallback</span>
              <span className="font-mono text-slate-200">
                {Number(fv.used_cold_start_fallback || 0) === 1
                  ? `Segment Prior (${fv.prior_tx_count_before_window} tx)`
                  : `Personal (${fv.prior_tx_count_before_window} tx)`}
              </span>
            </div>
          </div>
        )}
      </div>

      {/* SHAP Feature Attribution Bars */}
      <div className="rounded-xl bg-slate-900/90 border border-slate-800 p-4">
        <div className="flex items-center justify-between mb-3">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
            SHAP Reason Attributions (Deterministic LightGBM)
          </h3>
          <span className="text-[11px] font-mono text-slate-400">Top {shapChartData.length} drivers</span>
        </div>

        <div className="h-44 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={shapChartData} layout="vertical" margin={{ top: 4, right: 20, left: 10, bottom: 4 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" horizontal={false} />
              <XAxis type="number" tick={{ fill: '#94a3b8', fontSize: 10 }} stroke="#334155" />
              <YAxis
                type="category"
                dataKey="name"
                width={155}
                tick={{ fill: '#cbd5e1', fontSize: 10, fontFamily: 'monospace' }}
                stroke="#334155"
              />
              <Tooltip
                cursor={{ fill: 'rgba(99, 102, 241, 0.08)' }}
                contentStyle={{
                  backgroundColor: '#0f172a',
                  borderColor: '#334155',
                  borderRadius: '8px',
                  fontSize: '11px',
                  color: '#f1f5f9',
                }}
              />
              <ReferenceLine x={0} stroke="#64748b" />
              <Bar dataKey="contribution" radius={[0, 4, 4, 0]}>
                {shapChartData.map((entry, idx) => (
                  <Cell
                    key={`cell-${idx}`}
                    fill={entry.contribution >= 0 ? '#f43f5e' : '#10b981'}
                  />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>

        <div className="mt-2 space-y-1.5">
          {c.top_reasons.map((r) => (
            <div
              key={r.code}
              className="flex items-center justify-between text-xs px-2.5 py-1.5 rounded bg-slate-950/60 border border-slate-800/80"
            >
              <div className="min-w-0 pr-2">
                <span className="font-mono text-[11px] font-semibold text-slate-200">{r.code}</span>
                <span className="text-slate-400 ml-2">{r.label}</span>
              </div>
              <div className="shrink-0 flex items-center gap-2 font-mono text-[11px]">
                <span className="text-slate-400">val={String(r.value)}</span>
                <span className={r.contribution >= 0 ? 'text-rose-400 font-semibold' : 'text-emerald-400 font-semibold'}>
                  {r.contribution >= 0 ? `+${r.contribution.toFixed(2)}` : r.contribution.toFixed(2)}
                </span>
              </div>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}
