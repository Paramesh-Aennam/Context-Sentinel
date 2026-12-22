import { useState } from 'react';
import { CheckCircle2, FileText, History, Shield } from 'lucide-react';
import type { CaseDetailResponse, DecisionAction, DecisionResponse } from '../types/api';

interface DispositionAuditPaneProps {
  detail: CaseDetailResponse | null;
  onSubmitDecision: (action: DecisionAction, reason: string) => Promise<DecisionResponse>;
  isSubmitting: boolean;
}

const ACTIONS: { action: DecisionAction; tone: string }[] = [
  { action: 'Confirm', tone: 'border-rose-700/70 bg-rose-950/60 text-rose-200 hover:bg-rose-900/70' },
  { action: 'Escalate', tone: 'border-orange-700/70 bg-orange-950/60 text-orange-200 hover:bg-orange-900/70' },
  { action: 'Need info', tone: 'border-sky-700/70 bg-sky-950/60 text-sky-200 hover:bg-sky-900/70' },
  { action: 'Dismiss', tone: 'border-emerald-700/70 bg-emerald-950/60 text-emerald-200 hover:bg-emerald-900/70' },
];

export function DispositionAuditPane({
  detail,
  onSubmitDecision,
  isSubmitting,
}: DispositionAuditPaneProps) {
  const [selectedAction, setSelectedAction] = useState<DecisionAction>('Escalate');
  const [reason, setReason] = useState('');
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [lastResult, setLastResult] = useState<DecisionResponse | null>(null);

  if (!detail) {
    return (
      <aside className="p-5 flex items-center justify-center h-full text-xs text-slate-500 bg-slate-900/60">
        Select a case to record disposition and view audit trail.
      </aside>
    );
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    if (reason.trim().length < 3) {
      setErrorMsg('Rationale is required (at least 3 characters).');
      return;
    }
    try {
      const res = await onSubmitDecision(selectedAction, reason.trim());
      setLastResult(res);
      setReason('');
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to submit disposition.');
    }
  };

  return (
    <aside className="flex flex-col h-full overflow-y-auto p-4 space-y-4 bg-slate-900/70">
      {/* Analyst Disposition Form */}
      <form onSubmit={handleSubmit} className="rounded-xl bg-slate-950/80 border border-slate-800 p-4 space-y-3">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <FileText className="w-3.5 h-3.5 text-indigo-400" />
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
              Analyst Disposition
            </h3>
          </div>
          <span className="px-2 py-0.5 rounded text-[11px] font-mono bg-slate-800 text-slate-200 border border-slate-700">
            status: {detail.case.status}
          </span>
        </div>

        <div className="grid grid-cols-2 gap-1.5">
          {ACTIONS.map(({ action, tone }) => {
            const active = selectedAction === action;
            return (
              <button
                key={action}
                type="button"
                onClick={() => setSelectedAction(action)}
                className={`px-2.5 py-2 rounded-lg text-xs font-semibold border transition-all ${tone} ${
                  active ? 'ring-2 ring-indigo-400 ring-offset-1 ring-offset-slate-950' : 'opacity-75'
                }`}
              >
                {action}
              </button>
            );
          })}
        </div>

        <label className="block">
          <span className="block text-[11px] font-medium text-slate-300 mb-1">
            Required Audit Rationale
          </span>
          <textarea
            rows={3}
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            placeholder="Document behavioral, graph, and counter-evidence rationale..."
            className="w-full rounded-lg bg-slate-900 border border-slate-700 px-3 py-2 text-xs text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-indigo-500"
          />
        </label>

        {errorMsg && (
          <div className="text-xs text-rose-300 bg-rose-950/60 border border-rose-800/60 rounded px-2.5 py-1.5">
            {errorMsg}
          </div>
        )}

        {lastResult && lastResult.case_id === detail.case.case_id && (
          <div className="text-xs text-emerald-200 bg-emerald-950/50 border border-emerald-800/60 rounded px-2.5 py-2 flex items-start gap-2">
            <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" />
            <div>
              <div className="font-semibold">
                Recorded {lastResult.action} → {lastResult.status} (Audit #{lastResult.audit_log_id})
              </div>
              <div className="font-mono text-[10px] text-emerald-300/80">
                Idempotency-Key: {lastResult.idempotency_key}
              </div>
            </div>
          </div>
        )}

        <button
          type="submit"
          disabled={isSubmitting}
          className="w-full rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-60 px-3 py-2 text-xs font-semibold text-white transition-colors"
        >
          {isSubmitting ? 'Committing Atomic Transaction...' : `Record "${selectedAction}" Disposition`}
        </button>

        <p className="text-[10px] text-slate-500 flex items-center gap-1">
          <Shield className="w-3 h-3 text-slate-400 shrink-0" />
          Advisory only · Protected by DB row lock &amp; Idempotency-Key
        </p>
      </form>

      {/* Append-Only Audit Trail */}
      <div className="rounded-xl bg-slate-950/80 border border-slate-800 p-4 flex-1">
        <div className="flex items-center justify-between mb-3">
          <div className="flex items-center gap-2">
            <History className="w-3.5 h-3.5 text-amber-400" />
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
              Append-Only Audit Trail
            </h3>
          </div>
          <span className="px-1.5 py-0.5 rounded text-[10px] font-mono bg-amber-950/60 text-amber-300 border border-amber-800/50">
            IMMUTABLE
          </span>
        </div>

        {detail.audit_history.length === 0 ? (
          <div className="text-xs text-slate-500 py-3">
            No audit events recorded for {detail.case.case_id} yet.
          </div>
        ) : (
          <div className="space-y-2">
            {detail.audit_history.map((log) => (
              <div
                key={log.id}
                className="rounded-lg bg-slate-900/90 border border-slate-800 p-2.5 text-xs space-y-1"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono font-semibold text-indigo-300 text-[11px]">
                    #{log.id} · {log.action}
                  </span>
                  <span className="text-[10px] font-mono text-slate-500">
                    {new Date(log.created_at).toLocaleString('en-IN', {
                      month: 'short',
                      day: '2-digit',
                      hour: '2-digit',
                      minute: '2-digit',
                    })}
                  </span>
                </div>
                <div className="text-[11px] text-slate-400">
                  Actor: <span className="text-slate-200 font-mono">{log.actor_username}</span> ({log.actor_role})
                </div>
                <p className="text-xs text-slate-200">{log.reason}</p>
                {log.before_state && log.after_state && (
                  <div className="text-[10px] font-mono text-slate-500">
                    {JSON.stringify(log.before_state)} → {JSON.stringify(log.after_state)}
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </div>
    </aside>
  );
}
