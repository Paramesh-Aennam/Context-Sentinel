import { Search, SlidersHorizontal, Trash2 } from 'lucide-react';
import type { CaseSummary } from '../types/api';

interface AlertQueuePaneProps {
  cases: CaseSummary[];
  selectedCaseId: string | null;
  onSelectCase: (caseId: string) => void;
  tierFilter: string;
  onTierFilterChange: (tier: string) => void;
  statusFilter: string;
  onStatusFilterChange: (status: string) => void;
  sourceFilter: string;
  onSourceFilterChange: (source: string) => void;
  onClearCsvImports?: () => void;
  searchQuery: string;
  onSearchQueryChange: (q: string) => void;
  isLoading: boolean;
}

function tierBadgeClass(tier: CaseSummary['risk_tier']): string {
  if (tier === 'High') return 'bg-rose-950/80 text-rose-300 border-rose-700/60';
  if (tier === 'Medium') return 'bg-amber-950/80 text-amber-300 border-amber-700/60';
  return 'bg-emerald-950/70 text-emerald-300 border-emerald-700/60';
}

function statusBadgeClass(status: string): string {
  if (status === 'confirmed') return 'bg-rose-900/50 text-rose-200 border-rose-700/50';
  if (status === 'escalated') return 'bg-orange-900/50 text-orange-200 border-orange-700/50';
  if (status === 'dismissed') return 'bg-emerald-900/40 text-emerald-200 border-emerald-700/50';
  if (status === 'need_info') return 'bg-sky-900/50 text-sky-200 border-sky-700/50';
  return 'bg-slate-800 text-slate-300 border-slate-700';
}

export function AlertQueuePane({
  cases,
  selectedCaseId,
  onSelectCase,
  tierFilter,
  onTierFilterChange,
  statusFilter,
  onStatusFilterChange,
  sourceFilter,
  onSourceFilterChange,
  onClearCsvImports,
  searchQuery,
  onSearchQueryChange,
  isLoading,
}: AlertQueuePaneProps) {
  const hasCsvCases = cases.some((c) => c.source_tag === 'csv_import');
  return (
    <aside className="flex flex-col h-full bg-slate-900/70 border-r border-slate-800 overflow-hidden">
      <div className="p-3 border-b border-slate-800 space-y-2.5">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-1.5">
            <SlidersHorizontal className="w-3.5 h-3.5 text-indigo-400" />
            <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
              Prioritized Queue
            </h2>
          </div>
          <span className="text-[11px] font-mono text-slate-400">{cases.length} cases</span>
        </div>

        <div className="relative">
          <Search className="w-3.5 h-3.5 text-slate-500 absolute left-2.5 top-2.5" />
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => onSearchQueryChange(e.target.value)}
            placeholder="Filter case, city, segment..."
            className="w-full rounded-md bg-slate-950 border border-slate-800 pl-8 pr-2.5 py-1.5 text-xs text-slate-200 placeholder:text-slate-500 focus:outline-none focus:border-indigo-500"
          />
        </div>

        <div className="flex flex-wrap gap-1">
          {(['All', 'High', 'Medium', 'Low'] as const).map((tier) => (
            <button
              key={tier}
              type="button"
              onClick={() => onTierFilterChange(tier === 'All' ? '' : tier)}
              className={`px-2 py-0.5 rounded text-[11px] font-medium border transition-colors ${
                (tier === 'All' && !tierFilter) || tierFilter === tier
                  ? 'bg-indigo-600/30 border-indigo-500 text-indigo-200'
                  : 'bg-slate-950/60 border-slate-800 text-slate-400 hover:text-slate-200'
              }`}
            >
              {tier}
            </button>
          ))}
          <select
            aria-label="Filter by disposition status"
            value={statusFilter}
            onChange={(e) => onStatusFilterChange(e.target.value)}
            className="ml-auto rounded bg-slate-950 border border-slate-800 px-1.5 py-0.5 text-[11px] text-slate-300 focus:outline-none focus:border-indigo-500"
          >
            <option value="">All statuses</option>
            <option value="open">open</option>
            <option value="escalated">escalated</option>
            <option value="confirmed">confirmed</option>
            <option value="need_info">need_info</option>
            <option value="dismissed">dismissed</option>
          </select>
        </div>

        <div className="flex flex-wrap items-center gap-1 pt-0.5">
          {(
            [
              ['', 'All Sources'],
              ['seeded', 'Seeded'],
              ['csv_import', 'CSV'],
            ] as const
          ).map(([val, label]) => (
            <button
              key={label}
              type="button"
              onClick={() => onSourceFilterChange(val)}
              className={`px-2 py-0.5 rounded text-[10px] font-mono border transition-colors ${
                sourceFilter === val
                  ? 'bg-cyan-950/70 border-cyan-500 text-cyan-200'
                  : 'bg-slate-950/60 border-slate-800 text-slate-400 hover:text-slate-200'
              }`}
            >
              {label}
            </button>
          ))}
          {(hasCsvCases || sourceFilter === 'csv_import') && onClearCsvImports && (
            <button
              type="button"
              onClick={onClearCsvImports}
              title="Clear unreviewed CSV imports (keeps cases with audit logs)"
              className="ml-auto inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[10px] font-mono bg-slate-950 hover:bg-rose-950/60 text-slate-400 hover:text-rose-200 border border-slate-800"
            >
              <Trash2 className="w-2.5 h-2.5" />
              Reset CSV
            </button>
          )}
        </div>
      </div>

      <div className="flex-1 overflow-y-auto divide-y divide-slate-800/70">
        {isLoading && cases.length === 0 ? (
          <div className="p-4 text-xs text-slate-500">Loading ranked cases...</div>
        ) : cases.length === 0 ? (
          <div className="p-4 text-xs text-slate-500">No cases match active filters.</div>
        ) : (
          cases.map((c) => {
            const active = c.case_id === selectedCaseId;
            return (
              <button
                key={c.case_id}
                type="button"
                onClick={() => onSelectCase(c.case_id)}
                className={`w-full text-left p-3 transition-colors ${
                  active
                    ? 'bg-indigo-950/45 border-l-2 border-l-indigo-400'
                    : 'hover:bg-slate-800/40 border-l-2 border-l-transparent'
                }`}
              >
                <div className="flex items-center justify-between gap-2 mb-1">
                  <span className="font-mono text-xs font-bold text-white">{c.case_id}</span>
                  <span className={`px-1.5 py-0.5 rounded text-[11px] font-mono font-semibold border ${tierBadgeClass(c.risk_tier)}`}>
                    {c.risk_score.toFixed(1)} · {c.risk_tier}
                  </span>
                </div>

                <div className="flex items-center justify-between text-xs text-slate-300 mb-1.5">
                  <span className="truncate">{c.customer_name_masked}</span>
                  <span className="text-[11px] text-slate-500 font-mono">{c.home_city}</span>
                </div>

                <div className="flex flex-wrap items-center gap-1 mb-1.5">
                  <span className={`px-1.5 py-0.5 rounded text-[10px] font-mono border ${statusBadgeClass(c.status)}`}>
                    {c.status}
                  </span>
                  {c.source_tag === 'csv_import' && (
                    <span className="px-1.5 py-0.5 rounded text-[10px] font-mono bg-cyan-950/80 text-cyan-300 border border-cyan-700/60">
                      CSV
                    </span>
                  )}
                  {c.rule_score >= 45 && c.risk_score < 45 && (
                    <span className="px-1.5 py-0.5 rounded text-[10px] font-mono bg-emerald-950/60 text-emerald-300 border border-emerald-800/60">
                      Rule FP Avoided ({c.rule_score.toFixed(0)})
                    </span>
                  )}
                  {c.pattern_tags.slice(0, 2).map((tag) => (
                    <span
                      key={tag}
                      className="px-1.5 py-0.5 rounded text-[10px] bg-slate-800/80 text-slate-300 border border-slate-700/70 truncate max-w-[140px]"
                    >
                      {tag}
                    </span>
                  ))}
                </div>
              </button>
            );
          })
        )}
      </div>
    </aside>
  );
}
