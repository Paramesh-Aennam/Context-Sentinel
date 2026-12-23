import { useCallback, useEffect, useState } from 'react';
import { BarChart3, FileSpreadsheet, LogOut, RefreshCw, ShieldAlert } from 'lucide-react';
import {
  clearUnreviewedCsvCases,
  getAblationMetrics,
  getCaseDetail,
  getMe,
  listCases,
  loadStoredSession,
  login,
  revealCasePii,
  saveStoredSession,
  SentinelApiError,
  submitCaseDecision,
  triggerFdeTune,
} from './api/client';
import { AdvisoryBanner } from './components/AdvisoryBanner';
import { AlertQueuePane } from './components/AlertQueuePane';
import { CaseOverviewPane } from './components/CaseOverviewPane';
import { CsvIntakeModal } from './components/CsvIntakeModal';
import { DispositionAuditPane } from './components/DispositionAuditPane';
import { GovernancePanel } from './components/GovernancePanel';
import { LoginView } from './components/LoginView';
import { TimelineGraphPane } from './components/TimelineGraphPane';
import type {
  AblationMetricsResponse,
  CaseDetailResponse,
  CaseSummary,
  DecisionAction,
  DecisionResponse,
  FDETuneResponse,
  RevealPIIResponse,
  UserProfile,
} from './types/api';

export function App() {
  const [token, setToken] = useState<string | null>(() => loadStoredSession()?.access_token ?? null);
  const [user, setUser] = useState<UserProfile | null>(() => loadStoredSession()?.user ?? null);
  const [authError, setAuthError] = useState<string | null>(null);
  const [isLoggingIn, setIsLoggingIn] = useState(false);

  const [cases, setCases] = useState<CaseSummary[]>([]);
  const [isLoadingCases, setIsLoadingCases] = useState(false);
  const [selectedCaseId, setSelectedCaseId] = useState<string | null>(null);
  const [caseDetail, setCaseDetail] = useState<CaseDetailResponse | null>(null);
  const [ablation, setAblation] = useState<AblationMetricsResponse | null>(null);
  const [showGovernanceModal, setShowGovernanceModal] = useState(false);
  const [showCsvModal, setShowCsvModal] = useState(false);

  const [tierFilter, setTierFilter] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [sourceFilter, setSourceFilter] = useState('');
  const [searchQuery, setSearchQuery] = useState('');

  const [revealedPii, setRevealedPii] = useState<RevealPIIResponse | null>(null);
  const [piiError, setPiiError] = useState<string | null>(null);
  const [isRevealingPii, setIsRevealingPii] = useState(false);
  const [isSubmittingDecision, setIsSubmittingDecision] = useState(false);
  const [globalError, setGlobalError] = useState<string | null>(null);
  const [workbenchNotice, setWorkbenchNotice] = useState<string | null>(null);

  const handleLogout = useCallback(() => {
    saveStoredSession(null);
    setToken(null);
    setUser(null);
    setCases([]);
    setSelectedCaseId(null);
    setCaseDetail(null);
    setRevealedPii(null);
  }, []);

  const refreshQueue = useCallback(
    async (authToken: string) => {
      setIsLoadingCases(true);
      setGlobalError(null);
      try {
        const res = await listCases(authToken, {
          risk_tier: tierFilter || undefined,
          status: statusFilter || undefined,
          source: sourceFilter || undefined,
          search: searchQuery || undefined,
        });
        setCases(res.items);
        setSelectedCaseId((prev) => {
          if (prev && res.items.some((c) => c.case_id === prev)) return prev;
          return res.items[0]?.case_id ?? null;
        });
      } catch (err) {
        if (err instanceof SentinelApiError && err.status === 401) {
          handleLogout();
        } else {
          setGlobalError(err instanceof Error ? err.message : 'Failed to load case queue.');
        }
      } finally {
        setIsLoadingCases(false);
      }
    },
    [tierFilter, statusFilter, sourceFilter, searchQuery, handleLogout],
  );

  const refreshDetail = useCallback(
    async (authToken: string, caseId: string) => {
      try {
        const detail = await getCaseDetail(authToken, caseId);
        setCaseDetail(detail);
      } catch (err) {
        if (err instanceof SentinelApiError && err.status === 401) {
          handleLogout();
        } else {
          setGlobalError(err instanceof Error ? err.message : 'Failed to load case detail.');
        }
      }
    },
    [handleLogout],
  );

  const refreshAblation = useCallback(async (authToken: string) => {
    try {
      const ab = await getAblationMetrics(authToken);
      setAblation(ab);
    } catch {
      // Non-fatal header metrics refresh
    }
  }, []);

  useEffect(() => {
    if (!token) return;
    getMe(token)
      .then((me) => setUser(me))
      .catch(() => handleLogout());
  }, [token, handleLogout]);

  useEffect(() => {
    if (!token) return;
    void refreshQueue(token);
    void refreshAblation(token);
  }, [token, refreshQueue, refreshAblation]);

  useEffect(() => {
    if (!token || !selectedCaseId) {
      setCaseDetail(null);
      return;
    }
    setRevealedPii(null);
    setPiiError(null);
    void refreshDetail(token, selectedCaseId);
  }, [token, selectedCaseId, refreshDetail]);

  const handleLogin = async (username: string, password: string) => {
    setAuthError(null);
    setIsLoggingIn(true);
    try {
      const res = await login(username, password);
      saveStoredSession({ access_token: res.access_token, user: res.user });
      setToken(res.access_token);
      setUser(res.user);
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : 'Authentication failed.');
    } finally {
      setIsLoggingIn(false);
    }
  };

  const handleRevealPii = async () => {
    if (!token || !selectedCaseId) return;
    setPiiError(null);
    setIsRevealingPii(true);
    try {
      const pii = await revealCasePii(token, selectedCaseId);
      setRevealedPii(pii);
      await refreshDetail(token, selectedCaseId);
    } catch (err) {
      setPiiError(err instanceof Error ? err.message : 'PII reveal denied.');
    } finally {
      setIsRevealingPii(false);
    }
  };

  const handleSubmitDecision = async (action: DecisionAction, reason: string): Promise<DecisionResponse> => {
    if (!token || !selectedCaseId) {
      throw new Error('No active case selected.');
    }
    setIsSubmittingDecision(true);
    try {
      const idemKey = crypto.randomUUID();
      const res = await submitCaseDecision(token, selectedCaseId, action, reason, idemKey);
      await Promise.all([refreshQueue(token), refreshDetail(token, selectedCaseId)]);
      return res;
    } finally {
      setIsSubmittingDecision(false);
    }
  };

  const handleRunTune = async (notes: string): Promise<FDETuneResponse> => {
    if (!token) {
      throw new Error('Authentication required.');
    }
    const res = await triggerFdeTune(token, notes, true);
    await Promise.all([
      refreshAblation(token),
      refreshQueue(token),
      selectedCaseId ? refreshDetail(token, selectedCaseId) : Promise.resolve(),
    ]);
    return res;
  };

  const handleCsvImported = async (
    topCaseId: string | null,
    persistedIds: string[],
    filename: string,
  ): Promise<void> => {
    if (!token) return;
    setShowCsvModal(false);
    setTierFilter('');
    setStatusFilter('');
    setSourceFilter('');
    setSearchQuery('');
    const res = await listCases(token, {});
    setCases(res.items);
    const nextCase =
      (topCaseId && res.items.some((c) => c.case_id === topCaseId) ? topCaseId : null) ??
      res.items[0]?.case_id ??
      null;
    if (nextCase) {
      setSelectedCaseId(nextCase);
    }
    setWorkbenchNotice(
      `Imported ${persistedIds.length} case(s) from "${filename}" into the live workbench queue${
        nextCase ? ` · inspecting ${nextCase}` : ''
      }.`,
    );
  };

  const handleClearCsvImports = async () => {
    if (!token) return;
    setGlobalError(null);
    try {
      const res = await clearUnreviewedCsvCases(token);
      setSourceFilter('');
      await refreshQueue(token);
      setWorkbenchNotice(
        `Cleared ${res.removed} unreviewed CSV case(s); preserved ${res.preserved_audited} audited case(s).`,
      );
    } catch (err) {
      setGlobalError(err instanceof Error ? err.message : 'Failed to clear CSV imports.');
    }
  };

  if (!token || !user) {
    return <LoginView onLogin={handleLogin} errorMessage={authError} isSubmitting={isLoggingIn} />;
  }

  return (
    <div className="h-screen flex flex-col bg-slate-950 text-slate-100 overflow-hidden">
      <AdvisoryBanner />

      {/* Workbench Top Navigation */}
      <header className="h-12 shrink-0 bg-slate-900 border-b border-slate-800 px-4 flex items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-2">
            <ShieldAlert className="w-5 h-5 text-indigo-400" />
            <span className="font-bold text-sm tracking-tight text-white">Context Sentinel</span>
          </div>
          <span className="hidden sm:inline-block text-[11px] font-mono text-slate-400 border-l border-slate-700 pl-3">
            4-Pane Investigator Workbench · {ablation?.latest_model_run?.model_version || 'v1.0.0'}
          </span>
        </div>

        <div className="flex items-center gap-2.5">
          <button
            type="button"
            onClick={() => setShowCsvModal(true)}
            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-medium bg-indigo-950/80 hover:bg-indigo-900/80 text-cyan-300 border border-indigo-700/60"
          >
            <FileSpreadsheet className="w-3.5 h-3.5" />
            CSV Intake
          </button>

          {ablation && (
            <button
              type="button"
              onClick={() => setShowGovernanceModal((v) => !v)}
              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-medium bg-slate-800 hover:bg-slate-700 text-cyan-300 border border-slate-700"
            >
              <BarChart3 className="w-3.5 h-3.5" />
              Ablation &amp; Governance
            </button>
          )}

          <button
            type="button"
            onClick={() => {
              void refreshQueue(token);
              if (selectedCaseId) void refreshDetail(token, selectedCaseId);
            }}
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md text-xs bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            Refresh
          </button>

          <div className="hidden md:flex items-center gap-1.5 px-2.5 py-1 rounded-md bg-slate-950 border border-slate-800 text-xs">
            <span className="text-slate-300 font-medium">{user.username}</span>
            <span className="px-1.5 py-0.5 rounded text-[10px] font-mono bg-indigo-950 text-indigo-300 border border-indigo-800/60">
              {user.role}
            </span>
          </div>

          <button
            type="button"
            onClick={handleLogout}
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md text-xs bg-slate-800 hover:bg-rose-950/70 text-slate-300 hover:text-rose-200 border border-slate-700"
          >
            <LogOut className="w-3.5 h-3.5" />
            Sign out
          </button>
        </div>
      </header>

      {globalError && (
        <div className="bg-rose-950/70 border-b border-rose-700/60 px-4 py-2 text-xs text-rose-200">
          {globalError}
        </div>
      )}

      {workbenchNotice && (
        <div className="bg-cyan-950/70 border-b border-cyan-700/60 px-4 py-1.5 text-xs text-cyan-200 flex items-center justify-between gap-2">
          <span>{workbenchNotice}</span>
          <button
            type="button"
            onClick={() => setWorkbenchNotice(null)}
            className="text-cyan-300 hover:text-white font-mono text-[11px]"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* Model & Ablation Governance Panel */}
      {showGovernanceModal && ablation && (
        <GovernancePanel
          ablation={ablation}
          userRole={user.role}
          onClose={() => setShowGovernanceModal(false)}
          onRunTune={handleRunTune}
        />
      )}

      {showCsvModal && (
        <CsvIntakeModal
          token={token}
          onClose={() => setShowCsvModal(false)}
          onImportedToWorkbench={handleCsvImported}
        />
      )}

      {/* 4-Pane Workbench Layout */}
      <main className="flex-1 min-h-0 grid grid-cols-1 lg:grid-cols-12 overflow-hidden">
        <div className="lg:col-span-3 min-h-0 overflow-hidden">
          <AlertQueuePane
            cases={cases}
            selectedCaseId={selectedCaseId}
            onSelectCase={(cid) => setSelectedCaseId(cid)}
            tierFilter={tierFilter}
            onTierFilterChange={setTierFilter}
            statusFilter={statusFilter}
            onStatusFilterChange={setStatusFilter}
            sourceFilter={sourceFilter}
            onSourceFilterChange={setSourceFilter}
            onClearCsvImports={() => {
              void handleClearCsvImports();
            }}
            searchQuery={searchQuery}
            onSearchQueryChange={setSearchQuery}
            isLoading={isLoadingCases}
          />
        </div>

        <div className="lg:col-span-3 min-h-0 overflow-hidden">
          <CaseOverviewPane
            detail={caseDetail}
            userRole={user.role}
            revealedPii={revealedPii}
            piiError={piiError}
            isRevealingPii={isRevealingPii}
            onRevealPii={handleRevealPii}
            onHidePii={() => setRevealedPii(null)}
          />
        </div>

        <div className="lg:col-span-3 min-h-0 overflow-hidden">
          <TimelineGraphPane detail={caseDetail} />
        </div>

        <div className="lg:col-span-3 min-h-0 overflow-hidden">
          <DispositionAuditPane
            detail={caseDetail}
            onSubmitDecision={handleSubmitDecision}
            isSubmitting={isSubmittingDecision}
          />
        </div>
      </main>
    </div>
  );
}

export default App;
