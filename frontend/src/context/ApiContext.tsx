import React, { createContext, useContext, useEffect, useState } from 'react';
import {
  AskQaInput,
  AuthConfig,
  AuthMe,
  ClaimDetailResponse,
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
  QARetrievalRunDetail,
  QARetrievalRunSummary,
  QaStatus,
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
import { ApiClient, ApiError, ReportManifest, ReportVerificationResult } from '../services/api';
import { safeStorage } from '../lib/safeStorage';
import { accountDisplayName, isTokenExpired } from '../services/jwt';
import {
  consumeSessionFromUrl,
  externalAuthConfigured,
  refreshExternalSession,
  signInWithPassword as signInExternal,
  signOutExternal,
  signUpWithPassword as signUpExternal,
} from '../services/supabaseAuth';
import { feedKey, isUnreachable, offlineCache } from '../services/offlineCache';
import { savedAnswers } from '../services/savedAnswers';

interface ApiContextType {
  token: string | null;
  currentUser: AuthMe;
  /** Name or email for display; never used for authorisation. */
  displayName: string;
  isOnline: boolean;
  serverLive: boolean | null;
  serverReady: boolean | null;
  serverLatency: number | null;
  lastHealthCheck: string | null;
  /** ISO time of the last successful public feed sync (null if never synced). */
  lastSyncedAt: string | null;
  /** True while the portal is showing cached data because the server is unreachable. */
  usingCachedData: boolean;
  /** Backend auth capabilities; null until loaded. */
  authConfig: AuthConfig | null;
  /** True only when the backend confirms development personas can sign in. */
  devAuthEnabled: boolean;
  /** Grounded answering capability; null until checked (404 on old APIs → true). */
  qaAvailable: boolean | null;
  qaMessage: string | null;
  /** True when this build has a Supabase project AND the API verifies its JWTs. */
  externalAuthEnabled: boolean;
  /** Real account sign-in (Supabase email/password). */
  signInWithPassword: (email: string, password: string) => Promise<AuthMe>;
  /** Real account creation; returns needsConfirmation when Supabase emails a link. */
  registerWithPassword: (email: string, password: string) => Promise<{ needsConfirmation: boolean }>;
  /** Message from a Supabase email-confirmation redirect, if any. */
  authNotice: string | null;
  dismissAuthNotice: () => void;
  checkHealth: () => Promise<void>;
  loginDev: (subject: string, role: UserRole) => Promise<void>;
  setCustomToken: (token: string) => Promise<AuthMe>;
  logout: () => void;
  switchPersona: (role: UserRole) => Promise<void>;

  // Live Endpoints
  fetchFeed: (params?: { topic?: string; location?: string; cursor?: string; limit?: number }) => Promise<FeedResponse>;
  askQaAction: (body: AskQaInput, signal?: AbortSignal) => Promise<QAResponse>;
  fetchReport: (reportId: string) => Promise<ReportPayload>;
  fetchReportVersions: (reportId: string) => Promise<ReportPayload[]>;
  fetchReportManifest: (reportId: string, version?: number) => Promise<ReportManifest>;
  verifyReportManifestAction: (
    reportId: string,
    manifest: ReportManifest,
    version?: number
  ) => Promise<ReportVerificationResult>;
  publishReportAction: (reportId: string, changeReason?: string) => Promise<ReportPayload>;
  createSubmissionAction: (
    payload: CreateSubmissionPayload,
    idempotencyKey: string
  ) => Promise<SubmissionAccepted>;
  fetchSubmission: (id: string) => Promise<SubmissionDetail>;
  fetchSubmissionResult: (id: string) => Promise<SubmissionResult>;
  fetchSources: (adminView?: boolean) => Promise<SourceRead[]>;
  fetchAdminSource: (sourceId: string) => Promise<SourceRead>;
  createSourceAction: (payload: SourceCreate) => Promise<SourceRead>;
  seedSourcesAction: () => Promise<SourceRead[]>;
  patchSourceAction: (id: string, payload: SourcePatch) => Promise<SourceRead>;
  deleteSourceAction: (id: string) => Promise<void>;
  crawlSourceAction: (id: string) => Promise<{ id: string; status: string; status_url: string }>;
  fetchReviewQueue: (limit?: number) => Promise<ReviewQueueItem[]>;
  fetchQaRuns: (limit?: number) => Promise<QARetrievalRunSummary[]>;
  fetchQaRun: (runId: string) => Promise<QARetrievalRunDetail>;
  fetchUnextractedQueue: (limit?: number) => Promise<UnextractedSubmissionItem[]>;
  fetchClaimDetail: (claimId: string) => Promise<ClaimDetailResponse>;
  fetchEvidenceReviewQueue: (limit?: number) => Promise<EvidenceReviewQueue>;
  fetchEvidenceRanking: (limit?: number) => Promise<EvidenceRanking>;
  fetchReviewDocument: (documentId: string) => Promise<ReviewDocumentDetail>;
  fetchApprovedPages: () => Promise<ApprovedPage[]>;
  changePageUseAction: (
    documentId: string, action: 'withdraw' | 'restore', reviewDigest: string, reason: string
  ) => Promise<void>;
  rejectReviewDocumentAction: (
    documentId: string, reviewDigest: string, reason: string
  ) => Promise<{ rejected: boolean; already_rejected: boolean; rejected_at?: string | null }>;
  approveReviewDocumentAction: (
    documentId: string,
    body: DocumentApprovalRequest
  ) => Promise<DocumentApprovalResult>;
  decideAssessmentAction: (
    assessmentId: string,
    decision: ReviewDecision,
    reason?: string,
    finalLabel?: VerificationLabel | null
  ) => Promise<any>;
  proposeCorrectionAction: (
    claimId: string,
    payload: { label: VerificationLabel; summary: string; uncertainty?: string | null; reason: string }
  ) => Promise<any>;
  fetchNotifications: (limit?: number) => Promise<NotificationHistoryItem[]>;
  updatePreferencesAction: (subscriptions: NotificationPreferenceInput[]) => Promise<NotificationPreference[]>;
  fetchMetrics: () => Promise<string>;
}

const ApiContext = createContext<ApiContextType | null>(null);

const USER_ROLES: readonly UserRole[] = ['public_user', 'reviewer', 'admin'];

const isAuthMe = (value: unknown): value is AuthMe =>
  typeof value === 'object' &&
  value !== null &&
  typeof (value as AuthMe).subject === 'string' &&
  USER_ROLES.includes((value as AuthMe).role);

export const ApiProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [token, setToken] = useState<string | null>(() => {
    return safeStorage.get('election_auth_token') || null;
  });
  const [refreshToken, setRefreshToken] = useState<string | null>(() => {
    return safeStorage.get('election_refresh_token') || null;
  });

  const [currentUser, setCurrentUser] = useState<AuthMe>(() => {
    return safeStorage.getJson('election_current_user', isAuthMe) ?? { subject: 'anonymous', role: 'public_user' };
  });

  const [isOnline, setIsOnline] = useState<boolean>(navigator.onLine);
  const [serverLive, setServerLive] = useState<boolean | null>(null);
  const [serverReady, setServerReady] = useState<boolean | null>(null);
  const [serverLatency, setServerLatency] = useState<number | null>(null);
  const [lastHealthCheck, setLastHealthCheck] = useState<string | null>(null);
  const [lastSyncedAt, setLastSyncedAt] = useState<string | null>(null);
  const [usingCachedData, setUsingCachedData] = useState<boolean>(false);
  const [authConfig, setAuthConfig] = useState<AuthConfig | null>(null);
  const [qaStatus, setQaStatus] = useState<QaStatus | null>(null);
  const [authNotice, setAuthNotice] = useState<string | null>(null);

  const displayName = accountDisplayName(currentUser.subject, token);

  const apiClient = new ApiClient();

  // Only the backend can say whether demo personas are real on this deployment.
  const devAuthEnabled = authConfig?.dev_auth_enabled === true;
  const qaAvailable = qaStatus?.available ?? null;
  const qaMessage = qaStatus?.message ?? null;
  // Real account auth needs both halves: a Supabase project in this build and a
  // backend that verifies Supabase JWTs (authConfig.external_auth_ready). Until
  // the capability response arrives the build configuration decides.
  const externalAuthEnabled =
    externalAuthConfigured() && (authConfig === null || authConfig.external_auth_ready === true);

  const clearSession = () => {
    setToken(null);
    setRefreshToken(null);
    safeStorage.remove('election_auth_token');
    safeStorage.remove('election_refresh_token');
    const anon: AuthMe = { subject: 'anonymous', role: 'public_user' };
    setCurrentUser(anon);
    safeStorage.set('election_current_user', JSON.stringify(anon));
  };

  // Store an external (Supabase) session only after the backend confirms it.
  const applyExternalSession = async (session: {
    access_token: string;
    refresh_token: string | null;
  }): Promise<AuthMe> => {
    const me = (await apiClient.getMe({ token: session.access_token })).data;
    setToken(session.access_token);
    safeStorage.set('election_auth_token', session.access_token);
    if (session.refresh_token) {
      setRefreshToken(session.refresh_token);
      safeStorage.set('election_refresh_token', session.refresh_token);
    }
    setCurrentUser(me);
    safeStorage.set('election_current_user', JSON.stringify(me));
    return me;
  };

  const signInWithPassword = async (email: string, password: string): Promise<AuthMe> => {
    const session = await signInExternal(email, password);
    return applyExternalSession(session);
  };

  const registerWithPassword = async (
    email: string,
    password: string
  ): Promise<{ needsConfirmation: boolean }> => {
    // Send the confirmation link back to this deployment, not to the project's
    // default Site URL (a fresh Supabase project defaults to localhost, which a
    // phone cannot open).
    const redirectTo = typeof window !== 'undefined' ? window.location.origin : undefined;
    const outcome = await signUpExternal(email, password, redirectTo);
    if (!outcome.session) return { needsConfirmation: outcome.needsConfirmation };
    await applyExternalSession(outcome.session);
    return { needsConfirmation: false };
  };

  const dismissAuthNotice = () => setAuthNotice(null);

  // Supabase confirmation/magic/recovery links return here with the session in
  // the URL hash. Consume it once, then strip the hash so tokens are not left in
  // the address bar or browser history.
  useEffect(() => {
    const result = consumeSessionFromUrl(window.location.href);
    if (!result.session && !result.error) return;
    const cleanHash = () => {
      try {
        window.history.replaceState(null, '', window.location.pathname + window.location.search);
      } catch {
        /* history unavailable; the hash is still cleared on next navigation */
      }
    };
    if (!result.session) {
      setAuthNotice(result.error || 'That sign-in link could not be used.');
      cleanHash();
      return;
    }
    void (async () => {
      try {
        await applyExternalSession(result.session!);
      } catch {
        setAuthNotice('Your email was confirmed, but signing you in failed. Please sign in.');
      } finally {
        cleanHash();
      }
    })();
    // Runs once per page load; the URL is the input and is cleared immediately.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const refreshExternalIfPossible = async (): Promise<boolean> => {
    if (!refreshToken) return false;
    try {
      await applyExternalSession(await refreshExternalSession(refreshToken));
      return true;
    } catch {
      return false;
    }
  };

  // Monitor network connectivity
  useEffect(() => {
    const handleOnline = () => setIsOnline(true);
    const handleOffline = () => setIsOnline(false);
    window.addEventListener('online', handleOnline);
    window.addEventListener('offline', handleOffline);
    offlineCache.lastSyncedAt().then((t) => {
      if (t) setLastSyncedAt((current) => current ?? t);
    });
    return () => {
      window.removeEventListener('online', handleOnline);
      window.removeEventListener('offline', handleOffline);
    };
  }, []);

  const checkHealth = async () => {
    try {
      const liveRes = await apiClient.getLive();
      setServerLive(liveRes.data?.status === 'ok');
      setServerLatency(liveRes.latencyMs);

      try {
        const readyRes = await apiClient.getReady();
        setServerReady(readyRes.data?.status === 'ready');
      } catch {
        setServerReady(false);
      }
      setLastHealthCheck(new Date().toLocaleTimeString());
    } catch {
      setServerLive(false);
      setServerReady(false);
      setServerLatency(null);
      setLastHealthCheck(new Date().toLocaleTimeString());
    }
  };

  useEffect(() => {
    checkHealth();
    const interval = setInterval(checkHealth, 30000);
    return () => clearInterval(interval);
  }, []);

  // Capabilities, not guesses: the UI must not offer a demo sign-in or a
  // grounded-answer button that this deployment cannot serve. An older API that
  // lacks these routes is handled explicitly (no dev auth; answering assumed
  // available and its own 503 still explains itself).
  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const res = await apiClient.getAuthConfig();
        if (!cancelled) setAuthConfig(res.data);
      } catch {
        if (!cancelled) {
          setAuthConfig({
            dev_auth_enabled: false,
            reviewer_token_required: true,
            jwks_configured: false,
            message:
              'This deployment does not advertise its sign-in options. Use a reviewer token issued by the InfoTrust operator.',
          });
        }
      }
      const fallback: QaStatus = {
        available: true,
        provider: null,
        model: null,
        code: null,
        message: null,
        retrieval: { available: true, approved_sources_only: true },
      };
      try {
        const res = await apiClient.getQaStatus();
        if (!cancelled) setQaStatus(res.data);
      } catch {
        if (!cancelled) setQaStatus(fallback);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  // Validate session on token change or startup. A 401 from an expired Supabase
  // access token is refreshed once before the session is discarded.
  const refreshUserIdentity = async (activeToken: string | null) => {
    if (!activeToken) {
      setCurrentUser({ subject: 'anonymous', role: 'public_user' });
      safeStorage.remove('election_current_user');
      return;
    }
    try {
      const meRes = await apiClient.getMe({ token: activeToken });
      setCurrentUser(meRes.data);
      safeStorage.set('election_current_user', JSON.stringify(meRes.data));
    } catch (err) {
      if (err instanceof ApiError && err.statusCode === 401 && refreshToken) {
        if (await refreshExternalIfPossible()) return;
      }
      // Never keep a cached identity the backend did not confirm: an unverified
      // "reviewer" would show review screens whose API calls all fail.
      const anon: AuthMe = { subject: 'anonymous', role: 'public_user' };
      setCurrentUser(anon);
      safeStorage.remove('election_current_user');
      if (err instanceof ApiError && (err.statusCode === 401 || err.statusCode === 403)) {
        setToken(null);
        setRefreshToken(null);
        safeStorage.remove('election_auth_token');
        safeStorage.remove('election_refresh_token');
      }
    }
  };

  useEffect(() => {
    if (!token) return;
    if (isTokenExpired(token, 5)) {
      if (!refreshToken) {
        clearSession();
        return;
      }
      void (async () => {
        if (!(await refreshExternalIfPossible())) clearSession();
      })();
      return;
    }
    void refreshUserIdentity(token);
  }, [token, refreshToken]);

  // Refresh shortly before expiry so an active reviewer is not interrupted
  // mid-review; a failed refresh ends the session honestly.
  useEffect(() => {
    if (!token || !refreshToken) return;
    const timer = window.setInterval(() => {
      if (!isTokenExpired(token, 90)) return;
      void (async () => {
        if (!(await refreshExternalIfPossible())) clearSession();
      })();
    }, 30_000);
    return () => window.clearInterval(timer);
  }, [token, refreshToken]);

  const loginDev = async (subject: string, role: UserRole) => {
    if (!devAuthEnabled) {
      throw new Error(
        authConfig?.message ||
          'Demo sign-in is disabled on this deployment. Use a reviewer token issued by the InfoTrust operator.'
      );
    }
    if (role !== 'public_user') {
      // Reviewer/admin identities are issued by the operator, never self-signed
      // in the browser. Use "Sign in with a reviewer token" instead.
      throw new Error(
        'Reviewer and admin access needs a token issued by the InfoTrust operator. Use "Sign in with a reviewer token".'
      );
    }
    let accessToken: string;
    try {
      accessToken = (await apiClient.getDevToken(subject, role)).data.access_token;
    } catch (err) {
      if (err instanceof ApiError && (err.statusCode === 404 || err.statusCode === 403)) {
        throw new Error(
          'Demo sign-in is disabled on this deployment. Use a reviewer token issued by the InfoTrust operator.'
        );
      }
      throw new Error('Could not reach the InfoTrust server to start a demo session.');
    }
    // Never keep an identity the backend did not confirm. The browser must not
    // mint its own token: an unverified "citizen" would submit and then get 401.
    let me: AuthMe;
    try {
      me = (await apiClient.getMe({ token: accessToken })).data;
    } catch {
      throw new Error('The server rejected the demo session token. Please try again.');
    }
    setToken(accessToken);
    safeStorage.set('election_auth_token', accessToken);
    // A demo session has no external refresh token; never mix it with one.
    setRefreshToken(null);
    safeStorage.remove('election_refresh_token');
    setCurrentUser(me);
    safeStorage.set('election_current_user', JSON.stringify(me));
  };

  // Accepts a token only after the backend confirms it (GET /auth/me). The identity
  // shown is always the backend's, never one typed into the browser.
  const setCustomToken = async (newToken: string): Promise<AuthMe> => {
    const trimmed = newToken.trim();
    if (!trimmed) throw new Error('Paste the token first.');
    let me: AuthMe;
    try {
      me = (await apiClient.getMe({ token: trimmed })).data;
    } catch (err) {
      if (err instanceof ApiError && (err.statusCode === 401 || err.statusCode === 403)) {
        throw new Error('The server rejected this token. It may be expired or signed with an old secret.');
      }
      throw new Error('Could not reach the InfoTrust server to check the token.');
    }
    setToken(trimmed);
    safeStorage.set('election_auth_token', trimmed);
    // An operator-issued token is not refreshable here.
    setRefreshToken(null);
    safeStorage.remove('election_refresh_token');
    setCurrentUser(me);
    safeStorage.set('election_current_user', JSON.stringify(me));
    return me;
  };

  const logout = () => {
    if (token) void signOutExternal(token);
    clearSession();
  };

  const switchPersona = async (role: UserRole) => {
    const personas: Record<UserRole, { subject: string; role: UserRole }> = {
      public_user: { subject: 'citizen-kemi@example.org', role: 'public_user' },
      reviewer: { subject: 'reviewer-amina@example.org', role: 'reviewer' },
      admin: { subject: 'admin-chidi@example.org', role: 'admin' },
    };
    await loginDev(personas[role].subject, role);
  };

  // --- Strict Live Data Endpoint Implementations (Zero Mocking) ---

  // Public, published content falls back to the offline cache when the server
  // can't be reached, so the portal keeps working without a connection.
  const fetchFeed = async (params?: { topic?: string; location?: string; cursor?: string; limit?: number }): Promise<FeedResponse> => {
    const key = feedKey(params);
    try {
      const res = await apiClient.getFeed(params, { token });
      // Reject a malformed feed before it can be cached or rendered: an empty list
      // shown for a broken response would be indistinguishable from "no reports".
      if (!Array.isArray(res.data?.items)) {
        throw new Error('The feed response was malformed.');
      }
      const syncedAt = await offlineCache.saveFeed(key, res.data);
      setLastSyncedAt(syncedAt);
      setUsingCachedData(false);
      return res.data;
    } catch (err) {
      if (isUnreachable(err)) {
        const cached = await offlineCache.loadFeed<FeedResponse>(key);
        if (cached) {
          setUsingCachedData(true);
          setLastSyncedAt((current) => current ?? cached.syncedAt);
          return cached.data;
        }
      }
      throw err;
    }
  };

  const askQaAction = async (body: AskQaInput, signal?: AbortSignal): Promise<QAResponse> => {
    const res = await apiClient.askQa(body, { token, signal });
    // Kept on this device only. A spoken "What about Lagos?" is kept as the whole question.
    const asked = (body.earlier_questions?.length && res.data.understood_as) || body.text;
    void savedAnswers.keep(asked, res.data, false, [body.text, ...(body.earlier_questions ?? []).map((earlier) => earlier.question)]);
    if (res.data.outcome !== 'unavailable') void savedAnswers.stopWaiting(body.text);
    return res.data;
  };

  const fetchReport = async (reportId: string): Promise<ReportPayload> => {
    try {
      const res = await apiClient.getReport(reportId, { token });
      void offlineCache.saveReport(reportId, res.data);
      return res.data;
    } catch (err) {
      if (isUnreachable(err)) {
        const cached = await offlineCache.loadReport<ReportPayload>(reportId);
        if (cached) {
          setUsingCachedData(true);
          return cached.data;
        }
      }
      throw err;
    }
  };

  const fetchReportVersions = async (reportId: string): Promise<ReportPayload[]> => {
    try {
      const res = await apiClient.getReportVersions(reportId, { token });
      return res.data;
    } catch (err) {
      // Offline, only the latest cached version is known.
      if (isUnreachable(err)) {
        const cached = await offlineCache.loadReport<ReportPayload>(reportId);
        if (cached) return [cached.data];
      }
      throw err;
    }
  };

  const fetchReportManifest = async (reportId: string, version?: number): Promise<ReportManifest> => {
    try {
      const res = await apiClient.getReportManifest(reportId, version, { token });
      if (version === undefined) void offlineCache.saveManifest(reportId, res.data);
      return res.data;
    } catch (err) {
      if (isUnreachable(err) && version === undefined) {
        const cached = await offlineCache.loadManifest<ReportManifest>(reportId);
        if (cached) return cached.data;
      }
      throw err;
    }
  };

  const verifyReportManifestAction = async (
    reportId: string,
    manifest: ReportManifest,
    version?: number
  ): Promise<ReportVerificationResult> => {
    const res = await apiClient.verifyReportManifest(reportId, manifest, version, { token });
    return res.data;
  };

  const publishReportAction = async (reportId: string, changeReason?: string): Promise<ReportPayload> => {
    const res = await apiClient.publishReport(reportId, changeReason, { token });
    return res.data;
  };

  const createSubmissionAction = async (
    payload: CreateSubmissionPayload,
    idempotencyKey: string
  ): Promise<SubmissionAccepted> => {
    const res = await apiClient.createSubmission(payload, idempotencyKey, { token });
    return res.data;
  };

  const fetchSubmission = async (id: string): Promise<SubmissionDetail> => {
    const res = await apiClient.getSubmission(id, { token });
    return res.data;
  };

  const fetchSubmissionResult = async (id: string): Promise<SubmissionResult> => {
    const res = await apiClient.getSubmissionResult(id, { token });
    return res.data;
  };

  const fetchSources = async (adminView: boolean = false): Promise<SourceRead[]> => {
    const res = adminView
      ? await apiClient.getAdminSources({ token })
      : await apiClient.getPublicSources({ token });
    return res.data;
  };

  const fetchAdminSource = async (sourceId: string): Promise<SourceRead> => {
    const res = await apiClient.getAdminSource(sourceId, { token });
    return res.data;
  };

  const createSourceAction = async (payload: SourceCreate): Promise<SourceRead> => {
    const res = await apiClient.createAdminSource(payload, { token });
    return res.data;
  };

  const seedSourcesAction = async (): Promise<SourceRead[]> => {
    const res = await apiClient.seedAdminSources({ token });
    return res.data;
  };

  const patchSourceAction = async (id: string, payload: SourcePatch): Promise<SourceRead> => {
    const res = await apiClient.patchAdminSource(id, payload, { token });
    return res.data;
  };

  const deleteSourceAction = async (id: string): Promise<void> => {
    await apiClient.deleteAdminSource(id, { token });
  };

  const crawlSourceAction = async (id: string): Promise<{ id: string; status: string; status_url: string }> => {
    const res = await apiClient.crawlAdminSource(id, { token });
    return res.data;
  };

  const fetchReviewQueue = async (limit: number = 20): Promise<ReviewQueueItem[]> => {
    const res = await apiClient.getReviewQueue(limit, { token });
    return res.data;
  };

  const fetchUnextractedQueue = async (limit: number = 20): Promise<UnextractedSubmissionItem[]> => {
    const res = await apiClient.getUnextractedQueue(limit, { token });
    return res.data;
  };

  const fetchQaRuns = async (limit: number = 20): Promise<QARetrievalRunSummary[]> => {
    const res = await apiClient.getQaRuns(limit, { token });
    return res.data.items;
  };

  const fetchQaRun = async (runId: string): Promise<QARetrievalRunDetail> => {
    const res = await apiClient.getQaRun(runId, { token });
    return res.data;
  };

  const fetchClaimDetail = async (claimId: string): Promise<ClaimDetailResponse> => {
    const res = await apiClient.getClaimDetail(claimId, { token });
    return res.data;
  };

  const fetchEvidenceReviewQueue = async (limit: number = 50): Promise<EvidenceReviewQueue> => {
    const res = await apiClient.getEvidenceReviewQueue(limit, { token });
    return res.data;
  };

  const fetchEvidenceRanking = async (limit: number = 50): Promise<EvidenceRanking> => {
    const res = await apiClient.getEvidenceRanking(limit, { token });
    return res.data;
  };

  const fetchReviewDocument = async (documentId: string): Promise<ReviewDocumentDetail> => {
    const res = await apiClient.getReviewDocument(documentId, { token });
    return res.data;
  };

  const rejectReviewDocumentAction = async (documentId: string, reviewDigest: string, reason: string) =>
    (await apiClient.rejectReviewDocument(documentId, { expected_review_digest: reviewDigest, reason }, { token })).data;

  const fetchApprovedPages = async (): Promise<ApprovedPage[]> =>
    (await apiClient.getApprovedPages({ token })).data.items;

  const changePageUseAction = async (
    documentId: string, action: 'withdraw' | 'restore', reviewDigest: string, reason: string
  ) => {
    await apiClient.changePageUse(documentId, action, { expected_review_digest: reviewDigest, reason }, { token });
  };

  const approveReviewDocumentAction = async (
    documentId: string,
    body: DocumentApprovalRequest
  ): Promise<DocumentApprovalResult> => {
    const res = await apiClient.approveReviewDocument(documentId, body, { token });
    return res.data;
  };

  const decideAssessmentAction = async (
    assessmentId: string,
    decision: ReviewDecision,
    reason?: string,
    finalLabel?: VerificationLabel | null
  ): Promise<any> => {
    const res = await apiClient.decideAssessment(assessmentId, decision, reason, finalLabel, { token });
    return res.data;
  };

  const proposeCorrectionAction = async (
    claimId: string,
    payload: { label: VerificationLabel; summary: string; uncertainty?: string | null; reason: string }
  ): Promise<any> => {
    const res = await apiClient.proposeCorrection(claimId, payload, { token });
    return res.data;
  };

  const fetchNotifications = async (limit: number = 50): Promise<NotificationHistoryItem[]> => {
    const res = await apiClient.getNotifications(limit, { token });
    return res.data;
  };

  const updatePreferencesAction = async (subscriptions: NotificationPreferenceInput[]): Promise<NotificationPreference[]> => {
    const res = await apiClient.updateNotificationPreferences(subscriptions, { token });
    return res.data;
  };

  const fetchMetrics = async (): Promise<string> => {
    const res = await apiClient.getMetrics({ token });
    return res.data;
  };

  return (
    <ApiContext.Provider
      value={{
        token,
        currentUser,
        displayName,
        isOnline,
        serverLive,
        serverReady,
        serverLatency,
        lastHealthCheck,
        lastSyncedAt,
        usingCachedData,
        authConfig,
        devAuthEnabled,
        qaAvailable,
        qaMessage,
        externalAuthEnabled,
        signInWithPassword,
        registerWithPassword,
        authNotice,
        dismissAuthNotice,
        checkHealth,
        loginDev,
        setCustomToken,
        logout,
        switchPersona,

        fetchFeed,
        askQaAction,
        fetchReport,
        fetchReportVersions,
        fetchReportManifest,
        verifyReportManifestAction,
        publishReportAction,
        createSubmissionAction,
        fetchSubmission,
        fetchSubmissionResult,
        fetchSources,
        fetchAdminSource,
        createSourceAction,
        seedSourcesAction,
        patchSourceAction,
        deleteSourceAction,
        crawlSourceAction,
        fetchReviewQueue,
        fetchQaRuns,
        fetchQaRun,
        fetchUnextractedQueue,
        fetchClaimDetail,
        fetchEvidenceReviewQueue,
        fetchEvidenceRanking,
        fetchReviewDocument,
        rejectReviewDocumentAction,
        fetchApprovedPages,
        changePageUseAction,
        approveReviewDocumentAction,
        decideAssessmentAction,
        proposeCorrectionAction,
        fetchNotifications,
        updatePreferencesAction,
        fetchMetrics,
      }}
    >
      {children}
    </ApiContext.Provider>
  );
};

export const useApi = (): ApiContextType => {
  const context = useContext(ApiContext);
  if (!context) {
    throw new Error('useApi must be used within an ApiProvider');
  }
  return context;
};
