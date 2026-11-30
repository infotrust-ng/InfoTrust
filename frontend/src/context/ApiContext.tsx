import React, { createContext, useContext, useEffect, useState } from 'react';
import {
  AskQaInput,
  AuthMe,
  ClaimDetailResponse,
  FeedResponse,
  NotificationHistoryItem,
  NotificationPreference,
  NotificationPreferenceInput,
  QAResponse,
  ReportPayload,
  ReviewDecision,
  ReviewQueueItem,
  SourceCreate,
  SourcePatch,
  SourceRead,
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

interface ApiContextType {
  token: string | null;
  currentUser: AuthMe;
  isOnline: boolean;
  serverLive: boolean | null;
  serverReady: boolean | null;
  serverLatency: number | null;
  lastHealthCheck: string | null;
  checkHealth: () => Promise<void>;
  loginDev: (subject: string, role: UserRole) => Promise<void>;
  setCustomToken: (token: string, subject?: string, role?: UserRole) => Promise<void>;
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
    payload: {
      type: 'text' | 'url' | 'image' | 'pdf';
      text?: string;
      url?: string;
      language?: string;
      filename?: string;
      media_type?: string;
      content_base64?: string;
    },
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

  const apiClient = new ApiClient();

  // Monitor network connectivity
  useEffect(() => {
    const handleOnline = () => setIsOnline(true);
    const handleOffline = () => setIsOnline(false);
    window.addEventListener('online', handleOnline);
    window.addEventListener('offline', handleOffline);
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
      if (err instanceof ApiError && err.statusCode === 401) {
        // Expired or revoked session: fall back to anonymous access instead of keeping a
        // stale privileged identity. Network/backend failures keep the cached identity.
        setToken(null);
        safeStorage.remove('election_auth_token');
        setCurrentUser({ subject: 'anonymous', role: 'public_user' });
        safeStorage.remove('election_current_user');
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
      // Backend /api/v1/auth/dev-token enforces role == public_user;
      // Privileged roles (reviewer/admin) require signed tokens using JWT_DEV_SECRET
      accessToken = await createLocalDevJwt(subject, role);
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

  const setCustomToken = async (newToken: string, subject?: string, role?: UserRole) => {
    const trimmed = newToken.trim();
    setToken(trimmed);
    safeStorage.set('election_auth_token', trimmed);

    try {
      const meRes = await apiClient.getMe({ token: trimmed });
      setCurrentUser(meRes.data);
      safeStorage.set('election_current_user', JSON.stringify(meRes.data));
    } catch {
      if (subject && role) {
        const fallback: AuthMe = { subject, role };
        setCurrentUser(fallback);
        safeStorage.set('election_current_user', JSON.stringify(fallback));
      }
    }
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

  const fetchFeed = async (params?: { topic?: string; location?: string; cursor?: string; limit?: number }): Promise<FeedResponse> => {
    const res = await apiClient.getFeed(params, { token });
    return res.data;
  };

  const askQaAction = async (body: AskQaInput): Promise<QAResponse> => {
    const res = await apiClient.askQa(body, { token });
    return res.data;
  };

  const fetchReport = async (reportId: string): Promise<ReportPayload> => {
    const res = await apiClient.getReport(reportId, { token });
    return res.data;
  };

  const fetchReportVersions = async (reportId: string): Promise<ReportPayload[]> => {
    const res = await apiClient.getReportVersions(reportId, { token });
    return res.data;
  };

  const fetchReportManifest = async (reportId: string, version?: number): Promise<ReportManifest> => {
    const res = await apiClient.getReportManifest(reportId, version, { token });
    return res.data;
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
    payload: {
      type: 'text' | 'url' | 'image' | 'pdf';
      text?: string;
      url?: string;
      language?: string;
      filename?: string;
      media_type?: string;
      content_base64?: string;
    },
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
