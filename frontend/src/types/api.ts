export type VerificationLabel =
  | 'SUPPORTED'
  | 'CONTRADICTED'
  | 'PARTIALLY_SUPPORTED'
  | 'MISLEADING_CONTEXT'
  | 'OUTDATED'
  | 'UNVERIFIED'
  | 'INSUFFICIENT_EVIDENCE'
  | 'REVIEW_REQUIRED';

export type UserRole = 'public_user' | 'reviewer' | 'admin';

export type SubmissionType = 'text' | 'url' | 'image' | 'pdf';

export type SubmissionStatus =
  | 'received'
  | 'validating'
  | 'rejected'
  | 'queued'
  | 'processing'
  | 'awaiting_review'
  | 'completed'
  | 'failed';

export type SourceType = 'official' | 'media' | 'civil_society' | 'other';

export type CrawlMethod = 'rss' | 'sitemap' | 'api' | 'http' | 'browser';

export type ReviewDecision = 'approve' | 'reject' | 'request_changes';

export interface DataEnvelope<T> {
  data: T;
  request_id: string;
}

export interface ErrorEnvelope {
  error: {
    code: string;
    message: string;
    details?: any;
  };
  request_id: string;
}

export interface EvidenceItem {
  id?: string;
  url: string;
  publisher: string;
  excerpt: string;
  direction: 'supports' | 'contradicts' | 'context' | 'unknown';
  published_at?: string | null;
  retrieved_at: string;
}

export interface ReportPayload {
  report_id: string;
  version: number;
  claim: string;
  label: VerificationLabel;
  summary: string;
  context?: string | null;
  evidence: EvidenceItem[];
  uncertainty?: string | null;
  published_at: string;
  last_checked_at: string;
  review_status: string;
  previous_version?: number | null;
  change_reason?: string | null;
  integrity: {
    status: string;
    hash?: string;
  };
}

export interface FeedResponse {
  items: ReportPayload[];
  next_cursor: string | null;
  updated_since: string | null;
}

export interface SubmissionAccepted {
  id: string;
  status: SubmissionStatus;
  status_url: string;
  replayed: boolean;
}

export interface SubmissionDetail {
  id: string;
  type: SubmissionType;
  status: SubmissionStatus;
  original_url?: string | null;
  text?: string | null;
  filename?: string | null;
  media_type?: string | null;
  download_url?: string | null;
  created_at: string;
  updated_at: string;
  completed_at?: string | null;
}

export interface SubmissionVerdictClaim {
  claim_id: string;
  claim_text: string;
  verdict: VerificationLabel;
  summary: string;
  status: string;
  report_id?: string;
}

export interface SubmissionVerdictPayload {
  verdict?: VerificationLabel;
  label?: VerificationLabel;
  summary?: string;
  report_id?: string;
  report_url?: string;
  claims?: SubmissionVerdictClaim[];
}

export interface SubmissionResult {
  id: string;
  status: SubmissionStatus;
  result: SubmissionVerdictPayload | Record<string, any> | null;
}

export interface UnextractedSubmissionItem {
  submission_id: string;
  submission_type: string;
  status: string;
  text?: string | null;
  url?: string | null;
  language?: string | null;
  escalation?: {
    reason?: string;
    action?: string;
    escalated_to?: string;
    triage_metadata?: Record<string, any>;
    [key: string]: any;
  } | null;
  triage_reason?: string | null;
  user_id?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
}

export interface SourceRead {
  id: string;
  name: string;
  base_url: string;
  publisher: string;
  source_type: SourceType;
  jurisdiction?: string | null;
  allowed_domains: string[];
  allowed_paths?: string[] | null;
  crawl_method: CrawlMethod;
  rate_limit_per_minute: number;
  crawl_interval_seconds: number;
  priority: number;
  is_enabled: boolean;
  approved_at?: string | null;
  last_crawled_at?: string | null;
  last_success_at?: string | null;
  last_error_code?: string | null;
}

export interface SourceCreate {
  name: string;
  base_url: string;
  publisher: string;
  source_type: SourceType;
  jurisdiction?: string | null;
  allowed_domains: string[];
  allowed_paths?: string[] | null;
  crawl_method: CrawlMethod;
  rate_limit_per_minute: number;
  crawl_interval_seconds: number;
  priority: number;
  is_enabled: boolean;
  robots_policy_checked_at?: string | null;
  terms_reviewed_at?: string | null;
}

export interface SourcePatch {
  base_url?: string;
  source_type?: SourceType;
  crawl_method?: CrawlMethod;
  name?: string;
  publisher?: string;
  jurisdiction?: string;
  allowed_domains?: string[];
  allowed_paths?: string[];
  rate_limit_per_minute?: number;
  crawl_interval_seconds?: number;
  priority?: number;
  is_enabled?: boolean;
  robots_policy_checked_at?: string;
  terms_reviewed_at?: string;
}

export interface ReviewQueueItem {
  assessment_id: string;
  claim_id: string;
  label: string;
  status: string;
  created_at: string;
}

export interface ClaimAssessmentDetail {
  id: string;
  version: number;
  label: string;
  summary: string;
  uncertainty?: string | null;
  status: string;
}

export interface ClaimDetailResponse {
  claim_id: string;
  claim: string;
  assessments: ClaimAssessmentDetail[];
  evidence: EvidenceItem[];
}

export interface NotificationHistoryItem {
  id: string;
  report_id: string;
  channel: string;
  status: string;
  sent_at?: string | null;
  created_at: string;
}

export interface NotificationPreferenceInput {
  topic: string;
  location_scope?: string | null;
  enabled: boolean;
}

export interface NotificationPreference {
  id: string;
  topic: string;
  location_scope?: string | null;
  channel: string;
  enabled: boolean;
  created_at: string;
  updated_at: string;
}

export interface AuthMe {
  subject: string;
  role: UserRole;
}

// --- Grounded Electoral Question Answering Contracts ---
export type QALanguage = 'en' | 'pcm' | 'ha' | 'yo' | 'ig';

export interface PlainText {
  text: string;
  lang?: string;
}

export type StringOrPlainText = string | PlainText;

export const extractPlainText = (value: StringOrPlainText | undefined | null): string => {
  if (!value) return '';
  if (typeof value === 'string') return value;
  if (typeof value === 'object' && 'text' in value) return value.text || '';
  return String(value);
};

export type QAOutcome =
  | 'answered'
  | 'partially_answered'
  | 'insufficient_evidence'
  | 'conflicting_evidence'
  | 'under_review'
  | 'out_of_scope'
  | 'needs_clarification'
  | 'unavailable'
  | 'abstain_not_electoral'
  | 'clarification_needed';

export interface AskQaInput {
  text: string;
  selected_language?: QALanguage | null;
  entered_by?: 'keyboard' | 'voice';
  transcript_confirmed?: boolean | null;
}

export interface QAAnswerSource {
  evidence_id: string;
  kind: 'official_source' | 'published_report';
  publisher: string;
  url: string;
  published_at?: string | null;
  retrieved_at: string;
  superseded: boolean;
  report_finding?: string | null;
}

export interface QAAnswerStatement {
  text: StringOrPlainText;
  translation?: StringOrPlainText | null;
  source_ids: string[];
  outdated: boolean;
}

export interface QACaveat {
  key: string;
  text: StringOrPlainText;
}

export interface QADisplayBlock {
  role: 'headline' | 'clarification' | 'statement' | 'translation' | 'caveat' | 'source';
  text: StringOrPlainText;
}

export interface QAResponse {
  schema_version: string;
  question_id: string;
  original_question: string;
  original_language: string;
  language_source: 'user_selected' | 'detected' | 'unknown';
  outcome: QAOutcome;
  headline: StringOrPlainText;
  clarifications?: Array<{ prompt: StringOrPlainText; options?: string[] }>;
  statements: QAAnswerStatement[];
  sources: QAAnswerSource[];
  caveats: QACaveat[];
  display: QADisplayBlock[];
}

