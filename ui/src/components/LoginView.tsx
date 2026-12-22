import { useState } from 'react';
import { Lock, ShieldAlert, UserCheck } from 'lucide-react';
import { AdvisoryBanner } from './AdvisoryBanner';
import type { UserRole } from '../types/api';

interface DemoAccount {
  username: string;
  password: string;
  role: UserRole;
  title: string;
  permissions: string;
}

const DEMO_ACCOUNTS: DemoAccount[] = [
  {
    username: 'analyst',
    password: 'SentinelAnalyst!2026',
    role: 'analyst',
    title: 'Tier-1 Fraud Analyst',
    permissions: 'Triage queue, inspect SHAP & graph, submit dispositions (PII stays masked).',
  },
  {
    username: 'investigator',
    password: 'SentinelInvestigator!2026',
    role: 'investigator',
    title: 'Senior Fraud Investigator',
    permissions: 'Full triage + audited PII reveal on suspicious accounts.',
  },
  {
    username: 'risk_lead',
    password: 'SentinelLead!2026',
    role: 'risk_lead',
    title: 'Risk & FDE Lead',
    permissions: 'Full access + FDE model re-weighting & ablation governance.',
  },
];

interface LoginViewProps {
  onLogin: (username: string, password: string) => Promise<void>;
  errorMessage: string | null;
  isSubmitting: boolean;
}

export function LoginView({ onLogin, errorMessage, isSubmitting }: LoginViewProps) {
  const [username, setUsername] = useState('investigator');
  const [password, setPassword] = useState('SentinelInvestigator!2026');

  const handleSelectRole = (acct: DemoAccount) => {
    setUsername(acct.username);
    setPassword(acct.password);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    await onLogin(username.trim(), password);
  };

  return (
    <div className="min-h-screen flex flex-col bg-slate-950 text-slate-100">
      <AdvisoryBanner />
      <div className="flex-1 flex items-center justify-center p-6">
        <div className="w-full max-w-4xl grid grid-cols-1 md:grid-cols-5 bg-slate-900/90 border border-slate-800 rounded-xl shadow-2xl overflow-hidden">
          <div className="md:col-span-3 p-7 border-b md:border-b-0 md:border-r border-slate-800 bg-gradient-to-br from-slate-900 via-slate-900 to-indigo-950/30">
            <div className="flex items-center gap-2.5 mb-3">
              <div className="w-9 h-9 rounded-lg bg-indigo-600/20 border border-indigo-500/40 flex items-center justify-center">
                <ShieldAlert className="w-5 h-5 text-indigo-400" />
              </div>
              <div>
                <h1 className="text-lg font-bold tracking-tight text-white">Context Sentinel</h1>
                <p className="text-xs text-slate-400">Behavioral Fraud Intelligence · Team Mark33</p>
              </div>
            </div>

            <p className="text-xs text-slate-300 leading-relaxed mb-5">
              Select a synthetic operator role below to inspect point-in-time behavioral baselines, entity-graph mule rings, SHAP attributions, and immutable disposition auditing.
            </p>

            <div className="space-y-2.5">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                Quick-Fill RBAC Operator Roles
              </div>
              {DEMO_ACCOUNTS.map((acct) => {
                const selected = username === acct.username;
                return (
                  <button
                    key={acct.username}
                    type="button"
                    onClick={() => handleSelectRole(acct)}
                    className={`w-full text-left p-3 rounded-lg border transition-all ${
                      selected
                        ? 'bg-indigo-950/50 border-indigo-500/70 ring-1 ring-indigo-500/40'
                        : 'bg-slate-950/60 border-slate-800 hover:border-slate-700'
                    }`}
                  >
                    <div className="flex items-center justify-between mb-1">
                      <span className="text-sm font-semibold text-white flex items-center gap-2">
                        <UserCheck className="w-3.5 h-3.5 text-indigo-400" />
                        {acct.title}
                      </span>
                      <span className="px-2 py-0.5 rounded text-[11px] font-mono bg-slate-800 text-indigo-300 border border-slate-700">
                        {acct.role}
                      </span>
                    </div>
                    <p className="text-xs text-slate-400">{acct.permissions}</p>
                    <div className="mt-1.5 text-[11px] font-mono text-slate-500">
                      user: <span className="text-slate-300">{acct.username}</span>
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          <form onSubmit={handleSubmit} className="md:col-span-2 p-7 flex flex-col justify-center bg-slate-900">
            <div className="flex items-center gap-2 mb-5">
              <Lock className="w-4 h-4 text-indigo-400" />
              <h2 className="text-base font-semibold text-white">Operator Sign In</h2>
            </div>

            {errorMessage && (
              <div className="mb-4 rounded-lg bg-rose-950/60 border border-rose-700/60 px-3 py-2 text-xs text-rose-200">
                {errorMessage}
              </div>
            )}

            <label className="block mb-3">
              <span className="block text-xs font-medium text-slate-300 mb-1">Username</span>
              <input
                type="text"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                required
                className="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-sm text-white focus:outline-none focus:border-indigo-500"
              />
            </label>

            <label className="block mb-5">
              <span className="block text-xs font-medium text-slate-300 mb-1">Password</span>
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
                className="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-sm text-white focus:outline-none focus:border-indigo-500"
              />
            </label>

            <button
              type="submit"
              disabled={isSubmitting}
              className="w-full rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-60 px-4 py-2.5 text-sm font-semibold text-white transition-colors"
            >
              {isSubmitting ? 'Authenticating...' : 'Enter Investigation Workbench'}
            </button>

            <p className="mt-4 text-[11px] text-slate-500 leading-relaxed">
              Synthetic dataset only (`seed=42`). All actions, PII reveals, and dispositions are cryptographically logged in append-only PostgreSQL audit storage.
            </p>
          </form>
        </div>
      </div>
    </div>
  );
}
