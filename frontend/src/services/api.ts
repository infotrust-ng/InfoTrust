import type {
  AskQaInput,
  AuthConfig,
  AuthMe,
  ClaimDetailResponse,
  CommonAnswer,
  DocumentApprovalRequest,
  DocumentApprovalResult,
  ApprovedPage,
  EvidenceRanking,
  EvidenceReviewQueue,
  FeedResponse,
  NotificationHistoryItem,
  NotificationPreference,
  NotificationPreferenceInput,
  QAResponse,
  QALanguage,
  QARetrievalRunDetail,
  QARetrievalRunSummary,
  QASpeechBinding,
  QaStatus,
  SavedSourcesCheck,
  VoiceAgentSession,
  VoiceStatus,
  VoiceTranscription,
  ReportPayload,
  ReviewDecision,
  ReviewDocumentDetail,
  ReviewQueueItem,
  SourceCreate,
  SourcePatch,
  SourceRead,
  CreateSubmissionPayload,
  SubmissionAccepted,
  SubmissionDetail,
  SubmissionResult,
  UnextractedSubmissionItem,
  UserRole,
  VerificationLabel,
} from '../types/api';

export class ApiError extends Error {
  code: string;
  statusCode: number;
  details?: any;
  requestId?: string;
  /** Raw Retry-After header value (seconds or HTTP-date), when the server sent one. */
  retryAfter?: string | null;

  constructor(message: string, code: string, statusCode: number, details?: any, requestId?: string) {
    super(message);
    this.name = 'ApiError';
    this.code = code;
    this.statusCode = statusCode;
    this.details = details;
    this.requestId = requestId;
  }
}

export interface RequestOptions {
  headers?: Record<string, string>;
  token?: string | null;
  /** Optional AbortSignal so callers can enforce a UI timeout without leaking a hung request. */
  signal?: AbortSignal;
}

export type ReportManifest = Record<string, unknown>;

export interface ReportVerificationResult {
  outcome: string;
  report_id: string;
  report_version: number;
  computed_report_hash: string;
  expected_report_hash: string;
  hash_matches: boolean;
  independently_verified: boolean;
}

export function resolveDefaultApiBaseUrl(): string {
  try {
    const envUrl = (import.meta as unknown as { env?: Record<string, string | undefined> })?.env?.VITE_API_URL;
    if (envUrl) {
      return envUrl.replace(/\/api\/v1\/?$/, '').replace(/\/+$/, '');
    }
  } catch {
    // Node test runner fallback
  }
  return '';
}

export class ApiClient {
  private baseUrl: string;

  constructor(baseUrl: string = resolveDefaultApiBaseUrl()) {
    this.baseUrl = baseUrl.replace(/\/api\/v1\/?$/, '').replace(/\/+$/, '');
  }

  private async request<T>(
    endpoint: string,
    options: RequestInit & RequestOptions = {}
  ): Promise<{ data: T; requestId: string; latencyMs: number; status: number }> {
    const url = `${this.baseUrl}${endpoint}`;
    const headers: Record<string, string> = {
      Accept: 'application/json',
      ...((options.headers as Record<string, string>) || {}),
    };

    if (options.token) {
      headers['Authorization'] = `Bearer ${options.token}`;
    }

    if (options.body && !(options.body instanceof FormData) && typeof options.body === 'string') {
      headers['Content-Type'] = 'application/json';
    }

    const start = performance.now();
    let res: Response;
    try {
      res = await fetch(url, {
        ...options,
        headers,
      });
    } catch (err: any) {
      // Preserve caller-initiated aborts so the UI can distinguish a user/UI
      // timeout from a genuine network failure.
      if (err?.name === 'AbortError') throw err;
      throw new ApiError(
        err.message || 'Network request failed. Ensure backend server is running.',
        'NETWORK_ERROR',
        0
      );
    }
    const latencyMs = Math.round(performance.now() - start);

    const requestId = res.headers.get('X-Request-ID') || '';
    const contentType = res.headers.get('content-type') || '';

    if (contentType.includes('text/plain') || contentType.includes('application/openmetrics-text')) {
      const text = await res.text();
      if (!res.ok) {
        throw new ApiError(text, 'HTTP_ERROR', res.status, undefined, requestId);
      }
      return { data: text as unknown as T, requestId, latencyMs, status: res.status };
    }

    if (res.status === 204) {
      return { data: null as unknown as T, requestId, latencyMs, status: res.status };
    }

    // An HTML (or other non-JSON) body means the request never reached the API, e.g. a
    // static host's SPA fallback or a captive portal. Treat it as unavailability rather
    // than as an empty success that crashes callers.
    if (!contentType.includes('json')) {
      throw new ApiError(
        res.ok ? 'The verification service returned an unexpected response.' : `HTTP ${res.status}: ${res.statusText}`,
        res.ok ? 'UNEXPECTED_RESPONSE' : 'HTTP_ERROR',
        res.status,
        undefined,
        requestId
      );
    }

    let json: any;
    try {
      json = await res.json();
    } catch {
      throw new ApiError(
        res.ok ? 'The verification service returned malformed data.' : `HTTP ${res.status}: ${res.statusText}`,
        res.ok ? 'MALFORMED_RESPONSE' : 'HTTP_ERROR',
        res.status,
        undefined,
        requestId
      );
    }

    if (!res.ok) {
      const errorObj = json?.error || {};
      const apiError = new ApiError(
        errorObj.message || (typeof json?.detail === 'string' ? json.detail : '') || 'Request failed',
        errorObj.code || 'API_ERROR',
        res.status,
        errorObj.details,
        requestId || json?.request_id
      );
      apiError.retryAfter = res.headers.get('Retry-After');
      throw apiError;
    }

    const envelopeData = json?.data !== undefined ? json.data : json;
    return {
      data: envelopeData as T,
      requestId: json?.request_id || requestId,
      latencyMs,
      status: res.status,
    };
  }

  // --- Health Endpoints ---
  async getLive(options?: RequestOptions) {
    return this.request<{ status: string }>('/api/v1/health/live', {
      method: 'GET',
      ...options,
    });
  }

  async getReady(options?: RequestOptions) {
    return this.request<{ status: string }>('/api/v1/health/ready', {
      method: 'GET',
      ...options,
    });
  }

  async getMetrics(options?: RequestOptions) {
    return this.request<string>('/metrics', {
      method: 'GET',
      ...options,
    });
  }

  // --- Auth Endpoints ---
  async getAuthConfig(options?: RequestOptions) {
    return this.request<AuthConfig>('/api/v1/auth/config', {
      method: 'GET',
      ...options,
    });
  }

  async getDevToken(subject: string, role: UserRole = 'public_user', options?: RequestOptions) {
    return this.request<{ access_token: string; token_type: string }>('/api/v1/auth/dev-token', {
      method: 'POST',
      body: JSON.stringify({ subject, role }),
      ...options,
    });
  }

  async getMe(options?: RequestOptions) {
    return this.request<AuthMe>('/api/v1/auth/me', {
      method: 'GET',
      ...options,
    });
  }

  // --- Feed Endpoints ---
  async getFeed(
    params: {
      cursor?: string | null;
      limit?: number;
      updated_since?: string | null;
      topic?: string | null;
      location?: string | null;
    } = {},
    options?: RequestOptions
  ) {
    const q = new URLSearchParams();
    if (params.cursor) q.set('cursor', params.cursor);
    if (params.limit) q.set('limit', params.limit.toString());
    if (params.updated_since) q.set('updated_since', params.updated_since);
    if (params.topic) q.set('topic', params.topic);
    if (params.location) q.set('location', params.location);

    const queryString = q.toString() ? `?${q.toString()}` : '';
    return this.request<FeedResponse>(`/api/v1/feed${queryString}`, {
      method: 'GET',
      ...options,
    });
  }

  // --- Reports Endpoints ---
  async getReport(reportId: string, options?: RequestOptions) {
    return this.request<ReportPayload>(`/api/v1/reports/${reportId}`, {
      method: 'GET',
      ...options,
    });
  }

  async getReportVersions(reportId: string, options?: RequestOptions) {
    return this.request<ReportPayload[]>(`/api/v1/reports/${reportId}/versions`, {
      method: 'GET',
      ...options,
    });
  }

  async getReportManifest(reportId: string, version?: number, options?: RequestOptions) {
    const query = version ? `?version=${version}` : '';
    return this.request<ReportManifest>(`/api/v1/reports/${reportId}/manifest${query}`, {
      method: 'GET',
      ...options,
    });
  }

  async verifyReportManifest(
    reportId: string,
    manifest: ReportManifest,
    version?: number,
    options?: RequestOptions
  ) {
    return this.request<ReportVerificationResult>(`/api/v1/reports/${reportId}/verify`, {
      method: 'POST',
      body: JSON.stringify({ manifest, version: version || null }),
      ...options,
    });
  }

  async publishReport(reportId: string, changeReason?: string, options?: RequestOptions) {
    return this.request<ReportPayload>(`/api/v1/reports/${reportId}/publish`, {
      method: 'POST',
      body: JSON.stringify({ change_reason: changeReason || null }),
      ...options,
    });
  }

  // --- Submissions Endpoints ---
  async createSubmission(
    payload: CreateSubmissionPayload,
    idempotencyKey: string,
    options?: RequestOptions
  ) {
    return this.request<SubmissionAccepted>('/api/v1/submissions', {
      method: 'POST',
      body: JSON.stringify(payload),
      headers: {
        'Idempotency-Key': idempotencyKey,
        ...options?.headers,
      },
      ...options,
    });
  }

  async getSubmission(submissionId: string, options?: RequestOptions) {
    return this.request<SubmissionDetail>(`/api/v1/submissions/${submissionId}`, {
      method: 'GET',
      ...options,
    });
  }

  async getSubmissionResult(submissionId: string, options?: RequestOptions) {
    return this.request<SubmissionResult>(`/api/v1/submissions/${submissionId}/result`, {
      method: 'GET',
      ...options,
    });
  }

  // --- Sources Endpoints ---
  async getPublicSources(options?: RequestOptions) {
    return this.request<SourceRead[]>('/api/v1/sources', {
      method: 'GET',
      ...options,
    });
  }

  async getAdminSources(options?: RequestOptions) {
    return this.request<SourceRead[]>('/api/v1/admin/sources', {
      method: 'GET',
      ...options,
    });
  }

  async getAdminSource(sourceId: string, options?: RequestOptions) {
    return this.request<SourceRead>(`/api/v1/admin/sources/${sourceId}`, {
      method: 'GET',
      ...options,
    });
  }

  async createAdminSource(payload: SourceCreate, options?: RequestOptions) {
    return this.request<SourceRead>('/api/v1/admin/sources', {
      method: 'POST',
      body: JSON.stringify(payload),
      ...options,
    });
  }

  async seedAdminSources(options?: RequestOptions) {
    return this.request<SourceRead[]>('/api/v1/admin/sources/seed', {
      method: 'POST',
      ...options,
    });
  }

  async patchAdminSource(sourceId: string, payload: SourcePatch, options?: RequestOptions) {
    return this.request<SourceRead>(`/api/v1/admin/sources/${sourceId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
      ...options,
    });
  }

  async deleteAdminSource(sourceId: string, options?: RequestOptions) {
    return this.request<{ id: string; status: string }>(`/api/v1/admin/sources/${sourceId}`, {
      method: 'DELETE',
      ...options,
    });
  }

  async crawlAdminSource(sourceId: string, options?: RequestOptions) {
    return this.request<{ id: string; status: string; status_url: string }>(
      `/api/v1/admin/sources/${sourceId}/crawl`,
      {
        method: 'POST',
        ...options,
      }
    );
  }

  // --- Review Endpoints ---
  async getReviewQueue(limit: number = 20, options?: RequestOptions) {
    return this.request<ReviewQueueItem[]>(`/api/v1/review/queue?limit=${limit}`, {
      method: 'GET',
      ...options,
    });
  }

  async getUnextractedQueue(limit: number = 20, options?: RequestOptions) {
    return this.request<UnextractedSubmissionItem[]>(`/api/v1/review/unextracted?limit=${limit}`, {
      method: 'GET',
      ...options,
    });
  }

  async getEvidenceReviewQueue(limit: number = 50, options?: RequestOptions) {
    return this.request<EvidenceReviewQueue>(`/api/v1/review/evidence?limit=${limit}`, {
      method: 'GET',
      ...options,
    });
  }

  async getEvidenceRanking(limit: number = 50, options?: RequestOptions) {
    return this.request<EvidenceRanking>(`/api/v1/review/evidence/ranking?limit=${limit}`, {
      method: 'GET',
      ...options,
    });
  }

  async getReviewDocument(documentId: string, options?: RequestOptions) {
    return this.request<ReviewDocumentDetail>(
      `/api/v1/review/documents/${encodeURIComponent(documentId)}`,
      {
        method: 'GET',
        ...options,
      }
    );
  }

  async rejectReviewDocument(
    documentId: string,
    body: { expected_review_digest: string; reason: string },
    options?: RequestOptions
  ) {
    return this.request<{ rejected: boolean; already_rejected: boolean; rejected_at?: string | null }>(
      `/api/v1/review/documents/${encodeURIComponent(documentId)}/reject`,
      { method: 'POST', body: JSON.stringify(body), ...options }
    );
  }

  async getApprovedPages(options?: RequestOptions) {
    return this.request<{ items: ApprovedPage[] }>('/api/v1/review/approved-documents', { method: 'GET', ...options });
  }

  async changePageUse(
    documentId: string,
    action: 'withdraw' | 'restore',
    body: { expected_review_digest: string; reason: string },
    options?: RequestOptions
  ) {
    return this.request<{ in_use: boolean; changed: boolean }>(
      `/api/v1/review/documents/${encodeURIComponent(documentId)}/${action}`,
      { method: 'POST', body: JSON.stringify(body), ...options }
    );
  }

  async approveReviewDocument(
    documentId: string,
    body: DocumentApprovalRequest,
    options?: RequestOptions
  ) {
    return this.request<DocumentApprovalResult>(
      `/api/v1/review/documents/${encodeURIComponent(documentId)}/approve`,
      {
        method: 'POST',
        body: JSON.stringify(body),
        ...options,
      }
    );
  }

  async getClaimDetail(claimId: string, options?: RequestOptions) {
    return this.request<ClaimDetailResponse>(`/api/v1/review/claims/${claimId}`, {
      method: 'GET',
      ...options,
    });
  }

  async decideAssessment(
    assessmentId: string,
    decision: ReviewDecision,
    reason?: string,
    finalLabel?: VerificationLabel | null,
    options?: RequestOptions
  ) {
    const body: Record<string, any> = { decision, reason: reason || null };
    if (finalLabel) {
      body.final_label = finalLabel;
    }
    return this.request<{ assessment_id: string; status: string; report_id?: string | null }>(
      `/api/v1/review/assessments/${assessmentId}/decision`,
      {
        method: 'POST',
        body: JSON.stringify(body),
        ...options,
      }
    );
  }

  async proposeCorrection(
    claimId: string,
    payload: {
      label: VerificationLabel;
      summary: string;
      uncertainty?: string | null;
      reason: string;
    },
    options?: RequestOptions
  ) {
    return this.request<{ assessment_id: string; claim_id: string; status: string; version: number }>(
      `/api/v1/review/claims/${claimId}/corrections`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
        ...options,
      }
    );
  }

  // --- Grounded Question Answering Endpoints ---
  async getQaStatus(options?: RequestOptions) {
    return this.request<QaStatus>('/api/v1/qa/status', { method: 'GET', ...options });
  }

  async askQa(body: AskQaInput, options?: RequestOptions) {
    return this.request<QAResponse>('/api/v1/qa/ask', {
      method: 'POST',
      body: JSON.stringify(body),
      ...options,
    });
  }

  /** Only the numbers of the sources are sent, never a question. */
  async checkSavedSources(evidenceIds: string[], options?: RequestOptions) {
    return this.request<SavedSourcesCheck>('/api/v1/saved-answers/check', {
      method: 'POST',
      body: JSON.stringify({ evidence_ids: evidenceIds }),
      ...options,
    });
  }

  async getCommonAnswers(options?: RequestOptions) {
    return this.request<{ answers: CommonAnswer[] }>('/api/v1/saved-answers/common', { method: 'GET', ...options });
  }

  async getQaRuns(limit: number = 20, options?: RequestOptions) {
    return this.request<{ items: QARetrievalRunSummary[] }>(
      `/api/v1/qa/runs?limit=${Math.max(1, Math.min(100, limit))}`,
      { method: 'GET', ...options },
    );
  }

  async getQaRun(runId: string, options?: RequestOptions) {
    return this.request<QARetrievalRunDetail>(
      `/api/v1/qa/runs/${encodeURIComponent(runId)}`,
      { method: 'GET', ...options },
    );
  }

  // --- Online voice (no offline or browser speech fallback) ---
  async getVoiceStatus(options?: RequestOptions) {
    try {
      return await this.request<VoiceStatus>('/api/v1/voice/status', { method: 'GET', ...options });
    } catch (error) {
      // A frontend can be deployed ahead of the API. A missing route is not a
      // network failure: report the deployment state so the UI can say so.
      if (error instanceof ApiError && (error.statusCode === 404 || error.statusCode === 405)) {
        const status: VoiceStatus = {
          available: false,
          mode: 'online_only',
          code: 'VOICE_NOT_DEPLOYED',
          message:
            'This deployment does not include the voice service yet. You can still type your question or search approved sources.',
          speech_languages: [],
          max_upload_bytes: 0,
          max_duration_ms: 0,
          provider: null,
          agent: { available: false, id: null, wake_phrase: '', session_endpoint: null },
        };
        return { data: status, requestId: error.requestId || '', latencyMs: 0, status: error.statusCode };
      }
      throw error;
    }
  }

  /** A short-lived speech-provider Conversational AI session for this browser tab. */
  async getVoiceAgentSession(options?: RequestOptions) {
    return this.request<VoiceAgentSession>('/api/v1/voice/agent-session', {
      method: 'POST',
      ...options,
    });
  }

  /**
   * Sends recorded audio for transcription. Returns the transcript only, never an answer.
   * `hint` is the language to expect; the transcript may still be in another one.
   */
  async transcribeVoice(
    audio: Blob,
    mimeType: string,
    durationMs: number,
    hint?: QALanguage | null,
    options?: RequestOptions
  ) {
    const params = new URLSearchParams({ duration_ms: String(Math.max(1, Math.round(durationMs))) });
    if (hint) params.set('hint', hint);
    return this.request<VoiceTranscription>(`/api/v1/voice/transcribe?${params}`, {
      method: 'POST',
      body: audio,
      ...options,
      headers: { ...(options?.headers || {}), 'Content-Type': mimeType },
    });
  }

  /** Speaks a validated QA answer (bound by its speech_token). Resolves to WAV audio. */
  async speakAnswer(binding: QASpeechBinding, options?: RequestOptions): Promise<Blob> {
    let res: Response;
    try {
      res = await fetch(`${this.baseUrl}/api/v1/voice/speak`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Accept: 'audio/wav, application/json', ...(options?.headers || {}) },
        body: JSON.stringify(binding),
        signal: options?.signal,
      });
    } catch (err: any) {
      throw new ApiError(err?.message || 'Network request failed.', 'NETWORK_ERROR', 0);
    }
    if (!res.ok) {
      let json: any = null;
      try {
        json = await res.json();
      } catch {
        /* non-JSON error */
      }
      const e = json?.error || {};
      throw new ApiError(e.message || `HTTP ${res.status}`, e.code || 'API_ERROR', res.status, e.details, json?.request_id);
    }
    return res.blob();
  }

  // --- Notifications & Preferences Endpoints ---
  async getNotifications(limit: number = 50, options?: RequestOptions) {
    return this.request<NotificationHistoryItem[]>(`/api/v1/notifications?limit=${limit}`, {
      method: 'GET',
      ...options,
    });
  }

  async updateNotificationPreferences(
    subscriptions: NotificationPreferenceInput[],
    options?: RequestOptions
  ) {
    return this.request<NotificationPreference[]>('/api/v1/preferences/notifications', {
      method: 'PUT',
      body: JSON.stringify({ subscriptions }),
      ...options,
    });
  }
}

export const defaultApiClient = new ApiClient();
