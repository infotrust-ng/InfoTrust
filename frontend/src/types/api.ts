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

export type SubmissionType = 'text' | 'url' | 'image' | 'pdf' | 'audio' | 'video';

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

export type SubmissionStage =
  | 'queued'
  | 'extracting'
  | 'retrieving_evidence'
  | 'assessing'
  | 'awaiting_review'
  | 'completed'
  | 'failed';

export type MediaExtractionStatus = 'ok' | 'no_claims' | 'abstained' | 'failed' | 'unsupported';

export type ClaimProvenance =
  | { kind: 'timestamp'; start_ms: number; end_ms?: number | null; approximate?: boolean }
  | {
      kind: 'region';
      page?: number | null;
      box?: number[] | null;
      description?: string | null;
      approximate?: boolean;
    }
  | { kind: 'text_span'; start: number; end: number };

export interface PreliminaryCitation {
  document_id?: string;
  title?: string | null;
  source_url?: string | null;
  excerpt?: string | null;
}

export type VerdictCategory =
  | 'supported'
  | 'false'
  | 'misleading'
  | 'partially_true'
  | 'outdated'
  | 'unverified'
  | 'conflicting'
  | 'not_fact_checkable';

export type EvidenceStance = 'supports' | 'contradicts' | 'partial' | 'context' | 'outdated';

export interface PreliminaryEvidence {
  document_id?: string;
  title?: string | null;
  source_url?: string | null;
  publisher?: string | null;
  stance?: EvidenceStance | string | null;
  quote?: string | null;
  excerpt?: string | null;
  retrieved_at?: string | null;
  published_at?: string | null;
}

export interface PreliminaryValidation {
  quotes_verified?: number;
  quotes_rejected?: number;
  grounding?: 'agrees' | 'disagrees' | 'not_applicable' | string;
}

export type AttributionCheck = 'statement_found_in_source' | 'not_found' | 'not_checked';

export interface PreliminaryAssessment {
  status: 'pending' | 'available' | 'unavailable';
  label?: string | null;
  summary?: string | null;
  uncertainty?: string | null;
  requires_human_review?: boolean;
  review_reasons?: string[];
  citations?: PreliminaryCitation[];
  verdict_category?: VerdictCategory | string | null;
  evidence?: PreliminaryEvidence[] | null;
  validation?: PreliminaryValidation | null;
  attribution_check?: AttributionCheck | string | null;
}

/** AuditEvent `claim.structure` payload (version 1), produced by extraction. */
export interface ClaimStructure {
  version?: number;
  proposition?: string | null;
  speaker?: string | null;
  attribution?: 'reported_speech' | 'direct_quote' | 'none' | string | null;
  original_context?: string | null;
  negated?: boolean | null;
  modality?: 'asserted' | 'conditional' | 'hypothetical' | 'question' | 'prediction' | 'opinion' | string | null;
  kind?: 'factual' | 'opinion' | 'prediction' | 'satire' | 'other' | string | null;
  subject?: string | null;
  relation?: string | null;
  object?: string | null;
  dates?: string[] | null;
  quantities?: string[] | null;
  jurisdiction?: string | null;
  election_type?: string | null;
}

export interface AnalysedClaim {
  claim_id: string;
  claim_text: string;
  original_quote?: string | null;
  provenance?: ClaimProvenance | null;
  review_status?: 'pending' | 'under_review' | 'published' | string;
  preliminary?: PreliminaryAssessment | null;
  structure?: ClaimStructure | null;
}

export interface PreviousFactCheckMatch {
  report_id: string;
  version: number;
  claim: string;
  label?: string | null;
  published_at?: string | null;
  age_days?: number | null;
  similarity: number;
  stale: boolean;
  reuse: 'reviewer_must_confirm' | string;
  public_url: string;
}

export interface PreviousFactChecks {
  version: string;
  matches: PreviousFactCheckMatch[];
  notice: string;
}

/** Transparent review-queue priority. Not a verdict. */
export interface TriagePriority {
  score: number;
  band: 'urgent' | 'high' | 'normal' | 'low' | string;
  kind: string;
  checkworthy: boolean;
  electoral_relevant: boolean;
  harm_categories: string[];
  reasons: string[];
  version: string;
  notice: string;
  /** Review-queue only: ordering points for time waiting; not part of score. */
  waiting_bonus?: number;
}

export interface SubmissionAnalysis {
  media_kind: SubmissionType;
  language?: string | null;
  extraction_status: MediaExtractionStatus;
  extraction_note?: string | null;
  authenticity_notice?: string | null;
  /** Separate provenance/metadata report (never a fake/real score). */
  authenticity?: MediaAuthenticityReport | null;
  claims: AnalysedClaim[];
}

export interface MediaAuthenticityReport {
  status: 'inconclusive' | 'signals_found' | 'provenance_verified' | 'provenance_invalid' | string;
  c2pa?: { present: boolean; valid: boolean | null; issuer: string | null; note?: string } | null;
  metadata?: { findings: { signal: string; detail?: string }[] } | null;
  limitations?: string[];
  notice?: string;
  /** Steps a person can take to investigate the media (guidance, not a verdict). */
  investigation_steps?: string[];
}

export interface SubmissionResult {
  id: string;
  status: SubmissionStatus;
  stage?: SubmissionStage | null;
  result: SubmissionVerdictPayload | Record<string, any> | null;
  analysis?: SubmissionAnalysis | null;
}

export interface CreateSubmissionPayload {
  type: SubmissionType;
  text?: string;
  url?: string;
  language?: string;
  filename?: string;
  media_type?: string;
  content_base64?: string;
  duration_ms?: number;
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
  priority?: TriagePriority | null;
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
  priority?: TriagePriority | null;
  /** Reviewer-only: earlier published fact-checks that may state the same claim. Never a verdict on this claim. */
  previous_fact_checks?: PreviousFactChecks | null;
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
  /** Earlier questions in this voice conversation, oldest first. Only used to complete a follow-up. */
  earlier_questions?: EarlierQuestion[];
}

export type AskedBack = 'name' | 'date' | 'location' | 'scope' | 'reference';

export interface EarlierQuestion {
  question: string;
  asked_back?: AskedBack | null;
}

export interface QAAnswerSource {
  evidence_id: string;
  kind: 'official_source' | 'published_report';
  publisher: string;
  url: string;
  published_at?: string | null;
  retrieved_at: string;
  superseded: boolean;
  series_key?: string | null;
  version_number?: number | null;
  content_hash?: string | null;
  report_finding?: PlainText | null;
}

export interface QAAnswerStatement {
  text: StringOrPlainText;
  translation?: StringOrPlainText | null;
  source_ids: string[];
  outdated: boolean;
  /** Digits of the long numbers in this sentence that stand in the cited official page. */
  source_numbers?: string[];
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
  /** The whole question a follow-up was completed to; absent when it was answered as heard. */
  understood_as?: string;
  clarifications?: Array<{ kind?: string; prompt: StringOrPlainText; options?: string[] }>;
  statements: QAAnswerStatement[];
  sources: QAAnswerSource[];
  caveats: QACaveat[];
  display: QADisplayBlock[];
  /**
   * Wording in the question's language: fixed sentences in the same order as clarifications and caveats,
   * and the whole answer, unless part of it exists in English only. Null for English.
   */
  local?: {
    language: QALanguage;
    headline: string;
    clarifications: string[];
    caveats: string[];
    answer?: string | null;
    labels?: AnswerLabels | null;
  } | null;
  /** Voice only, with nothing answered: ask this question once the person has said that they meant it. */
  did_you_mean?: { question: string; language: QALanguage } | null;
  /** Exact validated answer text the backend will speak, bound by an HMAC token. Null when not speakable. */
  speech?: QASpeechBinding | null;
}

/** The fixed words on the card of a translated answer, in its language (backend: local_phrases.py). */
export interface AnswerLabels {
  your_answer: string;
  official_documents: string;
  never_guess: string;
  answer_for: string;
  words_meaning: string;
  where_from: string;
  official_source: string;
  notice: string;
  listen: string;
}

/** One of InfoTrust's common answers, for use without the internet (GET /api/v1/saved-answers/common). */
export interface CommonAnswer {
  id: string;
  language: QALanguage;
  questions: string[];
  text: string;
  english: string;
  sources: QAAnswerSource[];
  /** Null for English. */
  labels?: AnswerLabels | null;
  /** A native speaker's approved recording. There are none yet. */
  recording_url: string | null;
}

/** Which sources of saved answers are no longer in use (POST /api/v1/saved-answers/check). */
export interface SavedSourcesCheck {
  gone: string[];
  changed_at: string | null;
  now: string;
}

export interface QASpeechBinding {
  text: string;
  language: QALanguage;
  speech_token: string;
}

interface SignedReply {
  text: string;
  language: QALanguage;
  speech_token: string;
}

interface FixedReplies {
  /** Spoken when voice opens. */
  greeting?: SignedReply | null;
  thanks?: SignedReply | null;
  /** "Okay" after someone asked for a language. */
  switched?: SignedReply | null;
  /** The language question again, when the reply was unclear. */
  which_language?: SignedReply | null;
  /** Asks for something to be repeated that could not be made out. */
  say_again?: SignedReply | null;
  /** When that did not help. */
  offer_typing?: SignedReply | null;
  /** The list of languages, the only reply that names any. */
  languages?: SignedReply | null;
}

export interface VoiceStatus {
  available: boolean;
  mode: 'online_only';
  code: string | null;
  message: string | null;
  speech_languages: QALanguage[];
  max_upload_bytes: number;
  max_duration_ms: number;
  /** Voice-first additions; absent on older deployments (the UI treats them as unavailable). */
  provider?: 'elevenlabs' | null;
  wake_phrase?: string;
  /** The five questions to tap, and yes and no, in each language. Absent on older deployments. */
  prepared?: Partial<Record<QALanguage, { questions: string[]; yes: string; no: string }>>;
  /** Fixed replies that are not answers, signed for /voice/speak. Absent on older deployments. */
  replies?: FixedReplies & {
    /** The same replies in Pidgin, Hausa, Yoruba and Igbo. */
    by_language?: Partial<Record<QALanguage, FixedReplies>>;
    /** Only their words, for a language in which they cannot be said. */
    written?: Partial<Record<QALanguage, Record<string, string>>>;
  };
  agent?: {
    available: boolean;
    id: string | null;
    wake_phrase: string;
    session_endpoint: string | null;
  };
  tts?: { available: boolean; provider: string | null; model: string | null };
  stt?: { available: boolean; provider: string | null; model: string | null };
}

export interface VoiceAgentSession {
  signed_url: string;
  agent_id: string;
  provider: 'elevenlabs';
  wake_phrase: string;
  speech_languages: QALanguage[];
  experimental_languages: QALanguage[];
}

export interface QaStatus {
  available: boolean;
  provider: 'gemini' | 'mock' | null;
  model: string | null;
  code: string | null;
  message: string | null;
  retrieval: { available: boolean; approved_sources_only: boolean };
}

export interface QARetrievalRunSummary {
  id: string;
  created_at: string | null;
  correlation_id: string | null;
  question_id: string | null;
  question_hash: string;
  question_text: string | null;
  language: string | null;
  outcome: string | null;
  retriever: string;
  candidate_count: number;
  selected_count: number;
  retrieval_ms: number | null;
  selection_ms: number | null;
  error_code: string | null;
}

export interface QARetrievalCandidate {
  rank: number;
  evidence_id: string;
  kind: string | null;
  eligible: boolean;
  selected: boolean;
  score: number | null;
  scores: Record<string, unknown> | null;
  reasons: string[] | null;
  metadata: Record<string, unknown> | null;
}

export interface QARetrievalRunDetail extends QARetrievalRunSummary {
  diagnostics: Record<string, unknown> | null;
  config: Record<string, unknown> | null;
  candidates: QARetrievalCandidate[];
}

export interface AuthConfig {
  dev_auth_enabled: boolean;
  reviewer_token_required: boolean;
  jwks_configured: boolean;
  /** True when the API verifies Supabase-style JWTs (audience "authenticated"). */
  external_auth_ready?: boolean;
  message: string | null;
}

export interface VoiceTranscription {
  transcript: string;
  language: QALanguage | null;
  /** Whether the words are clear enough to move a conversation to that language. */
  language_clear?: boolean;
  /** False when it is none of the five languages, even listened to twice. */
  understood?: boolean;
  clarification_reasons: string[];
  requires_confirmation: true;
  model: string;
}


// --- Evidence document review (crawled official documents) ---

export type ElectionType =
  | 'presidential'
  | 'governorship'
  | 'senatorial'
  | 'house_of_representatives'
  | 'state_house_of_assembly'
  | 'local_government'
  | 'bye_election'
  | 'general';

/** Advice on which pending page to read first. Never part of what a reviewer approves. */
export interface EvidenceRankingItem {
  document_id: string;
  rank: number;
  /** 0–100: coverage_points (max 60) + quality_points (max 40). */
  score: number;
  coverage_points: number;
  quality_points: number;
  /** Common voter questions the page answers; `new` when no page in use answers it yet. */
  covers: { question: string; new: boolean }[];
  checks: { label: string; points: number; max: number }[];
  flags: string[];
}

export interface EvidenceRanking {
  version: string;
  questions_total: number;
  items: EvidenceRankingItem[];
}

export interface EvidenceReviewQueue {
  pending_documents: string[];
  pending_corrections: string[];
  conflicts: unknown[];
}

export interface ReviewDocumentRepresentation {
  document_id: string;
  source_id: string | null;
  series_key: string | null;
  version_number: number | null;
  canonical_url: string | null;
  content_type: string | null;
  title: string | null;
  publisher: string | null;
  content_hash: string | null;
  text_sha256: string | null;
  normalisation_version: string | number | null;
  replacement_only: boolean | null;
  jurisdiction: string | null;
  election_type: string | null;
  fact_key: string | null;
  fact_value: unknown;
  published_at: string | null;
  retrieved_at: string | null;
  effective_from: string | null;
  effective_until: string | null;
}

export interface ReviewDocumentSeriesVersion {
  id: string;
  version_number: number | null;
  content_hash: string | null;
  reviewed: boolean;
}

export interface ReviewDocumentDetail {
  representation: ReviewDocumentRepresentation;
  review_digest: string;
  text_content: string | null;
  reviewed: boolean;
  series_versions: ReviewDocumentSeriesVersion[];
  acquisition: Record<string, unknown> | null;
  /** Advice that pre-fills the approval form; not part of the review digest. Absent on older APIs. */
  suggested_scope?: ReviewScopeSuggestion | null;
}

export interface ReviewScopeSuggestion {
  jurisdiction: string;
  election_type: string;
  reason: string;
  version: string;
}

export interface DocumentApprovalScope {
  series_key: string;
  version_number: number;
  jurisdiction: string;
  election_type: ElectionType;
  effective_from: string | null;
  effective_until: string | null;
  replacement_only: boolean;
}

export interface DocumentApprovalRequest {
  expected_review_digest: string;
  scope: DocumentApprovalScope;
}

export interface DocumentApprovalResult {
  approved: boolean;
  already_approved: boolean;
  /** Recorded by the server at approval. Absent on older APIs. */
  approved_at?: string | null;
}

/** GET /api/v1/review/approved-documents */
export interface ApprovedPage {
  id: string;
  title: string | null;
  url: string | null;
  version_number: number | null;
  approved_at: string;
  in_use: boolean;
  review_digest: string;
}
