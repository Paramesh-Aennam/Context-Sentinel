import type {
  AblationMetricsResponse,
  ApiErrorEnvelope,
  AuditLogItem,
  CaseDetailResponse,
  CaseListResponse,
  CopilotSummary,
  CsvIngestResponse,
  DecisionAction,
  DecisionResponse,
  FDETuneResponse,
  RevealPIIResponse,
  TokenResponse,
  UserProfile,
} from '../types/api';

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000').replace(/\/$/, '');
const SESSION_STORAGE_KEY = 'context_sentinel_session_v1';

export class SentinelApiError extends Error {
  status: number;
  code: string;
  details: Record<string, unknown>;

  constructor(status: number, code: string, message: string, details: Record<string, unknown> = {}) {
    super(message);
    this.name = 'SentinelApiError';
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

export interface StoredSession {
  access_token: string;
  user: UserProfile;
}

export function loadStoredSession(): StoredSession | null {
  try {
    const raw = window.localStorage.getItem(SESSION_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as StoredSession;
    if (!parsed.access_token || !parsed.user?.username) return null;
    return parsed;
  } catch {
    return null;
  }
}

export function saveStoredSession(session: StoredSession | null): void {
  if (!session) {
    window.localStorage.removeItem(SESSION_STORAGE_KEY);
    return;
  }
  window.localStorage.setItem(SESSION_STORAGE_KEY, JSON.stringify(session));
}

async function parseResponseError(res: Response): Promise<SentinelApiError> {
  let errCode = `HTTP_${res.status}`;
  let errMsg = res.statusText || 'Request failed';
  let errDetails: Record<string, unknown> = {};
  try {
    const parsed = (await res.json()) as Partial<ApiErrorEnvelope>;
    if (parsed?.error) {
      errCode = parsed.error.code || errCode;
      errMsg = parsed.error.message || errMsg;
      errDetails = parsed.error.details || {};
    }
  } catch {
    // keep fallback HTTP error
  }
  return new SentinelApiError(res.status, errCode, errMsg, errDetails);
}

async function request<T>(
  path: string,
  options: {
    method?: string;
    token?: string | null;
    body?: unknown;
    headers?: Record<string, string>;
  } = {},
): Promise<T> {
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    ...(options.headers || {}),
  };
  if (options.token) {
    headers.Authorization = `Bearer ${options.token}`;
  }

  const res = await fetch(`${API_BASE_URL}${path}`, {
    method: options.method || 'GET',
    headers,
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
  });

  if (!res.ok) {
    throw await parseResponseError(res);
  }

  return (await res.json()) as T;
}

export async function login(username: string, password: string): Promise<TokenResponse> {
  return request<TokenResponse>('/api/v1/auth/login', {
    method: 'POST',
    body: { username, password },
  });
}

export async function getMe(token: string): Promise<UserProfile> {
  return request<UserProfile>('/api/v1/auth/me', { token });
}

export async function listCases(
  token: string,
  params: { status?: string; risk_tier?: string; source?: string; search?: string } = {},
): Promise<CaseListResponse> {
  const q = new URLSearchParams();
  if (params.status) q.set('status', params.status);
  if (params.risk_tier) q.set('risk_tier', params.risk_tier);
  if (params.source) q.set('source', params.source);
  if (params.search) q.set('search', params.search);
  const qs = q.toString();
  return request<CaseListResponse>(`/api/v1/cases${qs ? `?${qs}` : ''}`, { token });
}

export async function getCaseDetail(token: string, caseId: string): Promise<CaseDetailResponse> {
  return request<CaseDetailResponse>(`/api/v1/cases/${encodeURIComponent(caseId)}`, { token });
}

export async function revealCasePii(
  token: string,
  caseId: string,
  reason = 'Investigator identity verification during triage',
): Promise<RevealPIIResponse> {
  return request<RevealPIIResponse>(`/api/v1/cases/${encodeURIComponent(caseId)}/reveal-pii`, {
    method: 'POST',
    token,
    body: { reason },
  });
}

export async function submitCaseDecision(
  token: string,
  caseId: string,
  action: DecisionAction,
  reason: string,
  idempotencyKey: string,
): Promise<DecisionResponse> {
  return request<DecisionResponse>(`/api/v1/cases/${encodeURIComponent(caseId)}/decision`, {
    method: 'POST',
    token,
    headers: { 'Idempotency-Key': idempotencyKey },
    body: { action, reason },
  });
}

export async function listAuditLogs(
  token: string,
  caseId?: string,
): Promise<{ items: AuditLogItem[]; total: number }> {
  const qs = caseId ? `?case_id=${encodeURIComponent(caseId)}` : '';
  return request<{ items: AuditLogItem[]; total: number }>(`/api/v1/audit-logs${qs}`, { token });
}

export async function getAblationMetrics(token: string): Promise<AblationMetricsResponse> {
  return request<AblationMetricsResponse>('/api/v1/metrics/ablation', { token });
}

export async function getCopilotSummary(token: string, caseId: string): Promise<CopilotSummary> {
  return request<CopilotSummary>(`/api/v1/cases/${encodeURIComponent(caseId)}/copilot`, { token });
}

export async function triggerFdeTune(
  token: string,
  notes: string,
  applyReweight = true,
): Promise<FDETuneResponse> {
  return request<FDETuneResponse>('/api/v1/fde/tune', {
    method: 'POST',
    token,
    body: { notes, apply_reweight: applyReweight },
  });
}

export async function getSampleUnseenCsv(token: string): Promise<string> {
  const res = await fetch(`${API_BASE_URL}/api/v1/ingest/sample-csv`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!res.ok) {
    throw await parseResponseError(res);
  }
  return res.text();
}

export async function ingestCsvFile(
  token: string,
  file: File,
  persist = false,
): Promise<CsvIngestResponse> {
  const form = new FormData();
  form.append('file', file);
  const res = await fetch(`${API_BASE_URL}/api/v1/ingest/csv?persist=${persist ? 'true' : 'false'}`, {
    method: 'POST',
    headers: { Authorization: `Bearer ${token}` },
    body: form,
  });
  if (!res.ok) {
    throw await parseResponseError(res);
  }
  return (await res.json()) as CsvIngestResponse;
}

export async function clearUnreviewedCsvCases(
  token: string,
): Promise<{ removed: number; preserved_audited: number }> {
  return request<{ removed: number; preserved_audited: number }>('/api/v1/ingest/csv-cases', {
    method: 'DELETE',
    token,
  });
}
