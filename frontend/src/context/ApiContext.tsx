import React, { createContext, useContext, useEffect, useState } from 'react';
import {
  AskQaInput,
  AuthMe,
  ClaimDetailResponse,
  DocumentApprovalRequest,
  DocumentApprovalResult,
  EvidenceReviewQueue,
  FeedResponse,
  NotificationHistoryItem,
  NotificationPreference,
  NotificationPreferenceInput,
  QAResponse,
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
import { createLocalDevJwt } from '../services/crypto';
import { feedKey, isUnreachable, offlineCache } from '../services/offlineCache';

interface ApiContextType {
  token: string | null;
  currentUser: AuthMe;
  isOnline: boolean;
  serverLive: boolean | null;
  serverReady: boolean | null;
  serverLatency: number | null;
  lastHealthCheck: string | null;
  /** ISO time of the last successful public feed sync (null if never synced). */
  lastSyncedAt: string | null;
  /** True while the portal is showing cached data because the server is unreachable. */
  usingCachedData: boolean;
  checkHealth: () => Promise<void>;
  loginDev: (subject: string, role: UserRole) => Promise<void>;
  setCustomToken: (token: string) => Promise<AuthMe>;
  logout: () => void;
  switchPersona: (role: UserRole) => Promise<void>;

  // Live Endpoints
  fetchFeed: (params?: { topic?: string; location?: string; cursor?: string; limit?: number }) => Promise<FeedResponse>;
  askQaAction: (body: AskQaInput) => Promise<QAResponse>;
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
  fetchUnextractedQueue: (limit?: number) => Promise<UnextractedSubmissionItem[]>;
  fetchClaimDetail: (claimId: string) => Promise<ClaimDetailResponse>;
  fetchEvidenceReviewQueue: (limit?: number) => Promise<EvidenceReviewQueue>;
  fetchReviewDocument: (documentId: string) => Promise<ReviewDocumentDetail>;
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

  const apiClient = new ApiClient();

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

  // Validate session on token change or startup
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
      // Never keep a cached identity the backend did not confirm: an unverified
      // "reviewer" would show review screens whose API calls all fail.
      const anon: AuthMe = { subject: 'anonymous', role: 'public_user' };
      setCurrentUser(anon);
      safeStorage.remove('election_current_user');
      if (err instanceof ApiError && (err.statusCode === 401 || err.statusCode === 403)) {
        setToken(null);
        safeStorage.remove('election_auth_token');
      }
    }
  };

  useEffect(() => {
    if (token) {
      refreshUserIdentity(token);
    }
  }, [token]);

  const loginDev = async (subject: string, role: UserRole) => {
    let accessToken: string;
    if (role === 'public_user') {
      try {
        const res = await apiClient.getDevToken(subject, role);
        accessToken = res.data.access_token;
      } catch {
        // Fallback to local dev signature if dev-token endpoint unavailable
        accessToken = await createLocalDevJwt(subject, role);
      }
    } else {
      // Reviewer/admin identities are issued by the operator, never self-signed
      // in the browser. Use "Sign in with a reviewer token" instead.
      throw new Error(
        'Reviewer and admin access needs a token issued by the InfoTrust operator. Use "Sign in with a reviewer token".'
      );
    }

    setToken(accessToken);
    safeStorage.set('election_auth_token', accessToken);

    try {
      const meRes = await apiClient.getMe({ token: accessToken });
      setCurrentUser(meRes.data);
      safeStorage.set('election_current_user', JSON.stringify(meRes.data));
    } catch {
      const fallbackUser: AuthMe = { subject, role };
      setCurrentUser(fallbackUser);
      safeStorage.set('election_current_user', JSON.stringify(fallbackUser));
    }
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
    setCurrentUser(me);
    safeStorage.set('election_current_user', JSON.stringify(me));
    return me;
  };

  const logout = () => {
    setToken(null);
    safeStorage.remove('election_auth_token');
    const anon: AuthMe = { subject: 'anonymous', role: 'public_user' };
    setCurrentUser(anon);
    safeStorage.set('election_current_user', JSON.stringify(anon));
  };

  const switchPersona = async (role: UserRole) => {
    const personas: Record<UserRole, { subject: string; role: UserRole }> = {
      public_user: { subject: 'citizen-kemi@lagos.ng', role: 'public_user' },
      reviewer: { subject: 'reviewer-amina@elections.ng', role: 'reviewer' },
      admin: { subject: 'admin-chidi@inecnigeria.org', role: 'admin' },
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

  const askQaAction = async (body: AskQaInput): Promise<QAResponse> => {
    const res = await apiClient.askQa(body, { token });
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

  const fetchClaimDetail = async (claimId: string): Promise<ClaimDetailResponse> => {
    const res = await apiClient.getClaimDetail(claimId, { token });
    return res.data;
  };

  const fetchEvidenceReviewQueue = async (limit: number = 50): Promise<EvidenceReviewQueue> => {
    const res = await apiClient.getEvidenceReviewQueue(limit, { token });
    return res.data;
  };

  const fetchReviewDocument = async (documentId: string): Promise<ReviewDocumentDetail> => {
    const res = await apiClient.getReviewDocument(documentId, { token });
    return res.data;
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
        isOnline,
        serverLive,
        serverReady,
        serverLatency,
        lastHealthCheck,
        lastSyncedAt,
        usingCachedData,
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
        fetchUnextractedQueue,
        fetchClaimDetail,
        fetchEvidenceReviewQueue,
        fetchReviewDocument,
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
