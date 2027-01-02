import React, { useEffect, useState, useRef } from 'react';
import { useApi } from '../../context/ApiContext';
import { useAccessibility, useSay } from '../../context/AccessibilityContext';
import { QALanguage, QAResponse, ReportPayload, extractPlainText } from '../../types/api';
import { LANGUAGES, LANGUAGE_NAMES } from '../../services/voiceLanguage';
import { LabelBadge } from '../common/LabelBadge';
import { InfoTrustLogo } from '../common/InfoTrustLogo';
import { MediaLogosCarousel } from '../common/MediaLogosCarousel';
import { useFocusTrap } from '../../hooks/useFocusTrap';
import { PolicyModal, PolicyTopic } from '../common/PolicyModal';
import { labelMeaning } from '../../lib/plainLanguage';
import { WordsExplained } from '../common/WordsExplained';
import { TranslatedAnswerCard } from '../common/TranslatedAnswerCard';
import { AuditProofModal } from '../common/AuditProofModal';
import { ClaimSubmissionModal } from '../common/ClaimSubmissionModal';
import { SUBMISSIONS_OPEN } from '../../lib/features';
import { ListenToAnswerButton } from '../common/ListenToAnswerButton';
import { ChangeNote, OfflineAnswer, SaveNote, WaitingNotice, lookUpOffline, savedOnScreen, type NewerAnswer, type OfflineReply } from '../offline/OfflineAnswer';
import { answerContent, changeSince, isTranslated, savedAnswers, saysSomethingNew } from '../../services/savedAnswers';
import { didNotArrive } from '../../services/offlineCache';
import { VOICE_NEEDS_INTERNET } from '../../services/voiceAssistant';
import { VoiceWave } from '../common/VoiceWave';
import { calculateReportHash } from '../../services/crypto';
import {
  Search,
  Mic,
  History,
  X,
  Plus,
  Compass,
  FileCheck2,
  LayoutGrid,
  Send,
  ShieldCheck,
  ExternalLink,
  Globe,
  Eye,
  MapPin,
  FileText,
  Radio,
  AlertTriangle,
  Check,
  ChevronDown,
  CheckCircle2,
  Shield,
  Layers,
  Image as ImageIcon,
  Video,
  Upload,
  Cpu,
  Terminal,
  Lock,
  ArrowRight,
  Menu,
  Activity,
  FileSearch,
  Share2,
  Link2,
  Clipboard,
  MoreHorizontal,
  Sparkles,
  ChevronRight,
  ChevronLeft,
  UserCheck,
  User,
  Sun,
  Moon,
  Mail,
} from 'lucide-react';

const TwitterIcon: React.FC<{ className?: string }> = ({ className = 'w-4 h-4' }) => (
  <svg className={className} viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
    <path d="M18.244 2.25h3.308l-7.227 8.26 8.502 11.24H16.17l-5.214-6.817L4.99 21.75H1.68l7.73-8.835L1.254 2.25H8.08l4.713 6.231zm-1.161 17.52h1.833L7.084 4.126H5.117z" />
  </svg>
);

const FacebookIcon: React.FC<{ className?: string }> = ({ className = 'w-4 h-4' }) => (
  <svg className={className} viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
    <path d="M24 12.073c0-6.627-5.373-12-12-12s-12 5.373-12 12c0 5.99 4.388 10.954 10.125 11.854v-8.385H7.078v-3.47h3.047V9.43c0-3.007 1.792-4.669 4.533-4.669 1.312 0 2.686.235 2.686.235v2.953H15.83c-1.491 0-1.956.925-1.956 1.874v2.25h3.328l-.532 3.47h-2.796v8.385C19.612 23.027 24 18.062 24 12.073z" />
  </svg>
);

const InstagramIcon: React.FC<{ className?: string }> = ({ className = 'w-4 h-4' }) => (
  <svg className={className} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <rect width="20" height="20" x="2" y="2" rx="5" ry="5" />
    <path d="M16 11.37A4 4 0 1 1 12.63 8 4 4 0 0 1 16 11.37z" />
    <line x1="17.5" x2="17.51" y1="6.5" y2="6.5" />
  </svg>
);

const GithubIcon: React.FC<{ className?: string }> = ({ className = 'w-4 h-4' }) => (
  <svg className={className} viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
    <path fillRule="evenodd" clipRule="evenodd" d="M12 2C6.477 2 2 6.484 2 12.017c0 4.425 2.865 8.18 6.839 9.504.5.092.682-.217.682-.483 0-.237-.008-.868-.013-1.703-2.782.605-3.369-1.343-3.369-1.343-.454-1.158-1.11-1.466-1.11-1.466-.908-.62.069-.608.069-.608 1.003.07 1.53 1.032 1.53 1.032.892 1.53 2.341 1.088 2.91.832.092-.647.35-1.088.636-1.338-2.22-.253-4.555-1.113-4.555-4.951 0-1.093.39-1.988 1.029-2.688-.103-.253-.446-1.272.098-2.65 0 0 .84-.27 2.75 1.026A9.564 9.564 0 0112 6.844c.85.004 1.705.115 2.504.337 1.909-1.296 2.747-1.027 2.747-1.027.546 1.379.202 2.398.1 2.651.64.7 1.028 1.595 1.028 2.688 0 3.848-2.339 4.695-4.566 4.943.359.309.678.92.678 1.855 0 1.338-.012 2.419-.012 2.747 0 .268.18.58.688.482A10.019 10.019 0 0022 12.017C22 6.484 17.522 2 12 2z" />
  </svg>
);

// After this long the page says that it is still checking.
const QA_STILL_CHECKING_MS = 3_000;
// A late answer: until it comes, show the saved answer to the same question, if there is one.
const QA_SHOW_SAVED_MS = 5_000;
// Most answers take under 10 seconds. The first one after a quiet time needs about 25 more, while
// the server starts. Nobody should wait longer than this. The server finishes the answer and keeps
// it, so a second try is usually quick.
const QA_SEARCH_TIMEOUT_MS = 30_000;

/** Turn transport/provider failures into honest, non-technical citizen copy. */
function describeQaFailure(err: any): string {
  const code = err?.code;
  const status = err?.statusCode;
  if (code === 'QA_NOT_CONFIGURED') {
    return SUBMISSIONS_OPEN
      ? 'Grounded answers are not configured on this deployment. You can still search published reports or submit a claim for human review.'
      : 'Grounded answers are not configured on this deployment. You can still search published reports.';
  }
  if (code === 'PROVIDER_BUSY') {
    return 'Many people are asking questions right now. No answer was guessed; please try again in a few seconds.';
  }
  if (code === 'RETRIEVAL_TIMEOUT') {
    return 'The evidence search took too long. No answer was guessed; please try again.';
  }
  if (code === 'RETRIEVAL_UNAVAILABLE') {
    return 'Evidence retrieval is temporarily unavailable. No answer was guessed; please try again.';
  }
  if (code === 'NETWORK_ERROR' || status === 0) {
    return 'The answer service could not be reached. Check your connection and try again; no answer was guessed.';
  }
  return SUBMISSIONS_OPEN
    ? 'The grounded-answer service is temporarily unavailable. No answer was guessed; you can still search published reports or submit a claim for human review.'
    : 'The grounded-answer service is temporarily unavailable. No answer was guessed; you can still search published reports.';
}

interface PublicPortalViewProps {
  onSelectReport: (reportId: string) => void;
  onOpenWorkspace: () => void;
  onOpenAuth: (intent?: 'submit' | 'general') => void;
  onSubmitClaim: () => void;
  onOpenA11y?: () => void;
  onOpenPastQuestions: () => void;
  /** A past question that the person wants to send now. */
  askNow?: { question: string } | null;
}

type VerificationType = 'text' | 'link' | 'media' | 'audio';

export const PublicPortalView: React.FC<PublicPortalViewProps> = ({
  onSelectReport,
  onOpenWorkspace,
  onOpenAuth,
  onSubmitClaim,
  onOpenA11y,
  onOpenPastQuestions,
  askNow,
}) => {
  const { fetchFeed, askQaAction, currentUser, displayName, logout, isOnline, usingCachedData, qaAvailable } = useApi();
  const {
    isListening,
    voicePhase,
    getVoiceLevel,
    startListening,
    stopListening,
    cancelListening,
    plainLanguage,
    highContrast,
    toggleHighContrast,
  } = useAccessibility();
  const say = useSay();

  // Scroll detection for floating pill header & pipeline reveal
  const [isScrolled, setIsScrolled] = useState(false);
  const [pipelineRevealed, setPipelineRevealed] = useState(false);
  const [activePipelineStep, setActivePipelineStep] = useState(0);
  const pipelineRef = useRef<HTMLElement>(null);

  // Grounded QA State (POST /api/v1/qa/ask)
  const [qaLoading, setQaLoading] = useState(false);
  const [qaResponse, setQaResponse] = useState<QAResponse | null>(null);
  const [qaError, setQaError] = useState<string | null>(null);
  const [qaQuestion, setQaQuestion] = useState<string | null>(null);
  // InfoTrust is slow or could not be reached: a saved answer, or the kept question.
  const [offlineReply, setOfflineReply] = useState<OfflineReply | null>(null);
  const offlineRef = useRef<OfflineReply | null>(null);
  const showOffline = (reply: OfflineReply | null) => {
    offlineRef.current = reply;
    setOfflineReply(reply);
  };
  const [newerAnswer, setNewerAnswer] = useState<NewerAnswer | null>(null);
  const [qaStillChecking, setQaStillChecking] = useState(false);
  // The question to ask once more, when another try can help.
  const [qaRetry, setQaRetry] = useState<{ query: string; aloud: boolean; language?: QALanguage } | null>(null);
  const [searchValidation, setSearchValidation] = useState<string | null>(null);
  const qaAbortRef = useRef<AbortController | null>(null);

  // Modals & Production Navigation
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [auditMode, setAuditMode] = useState<'architecture' | 'live'>('architecture');
  const [auditModalOpen, setAuditModalOpen] = useState(false);
  const [selectedAuditReport, setSelectedAuditReport] = useState<ReportPayload | null>(null);
  const [policyModalOpen, setPolicyModalOpen] = useState(false);
  const [policyTopic, setPolicyTopic] = useState<PolicyTopic>('editorial');
  const [claimModalOpen, setClaimModalOpen] = useState(false);
  const mobileDrawerRef = useRef<HTMLDivElement>(null);

  useFocusTrap(mobileDrawerRef, mobileMenuOpen, () => setMobileMenuOpen(false));

  useEffect(() => {
    const handleScroll = () => {
      setIsScrolled(window.scrollY > 50);

      if (pipelineRef.current) {
        const rect = pipelineRef.current.getBoundingClientRect();
        const windowHeight = window.innerHeight;
        // Trigger reveal when top enters 85% of viewport
        if (rect.top < windowHeight * 0.85) {
          setPipelineRevealed(true);
        }
        // Calculate active step as user scrolls through section
        if (rect.top < windowHeight * 0.7 && rect.bottom > 0) {
          const sectionScrolled = windowHeight * 0.7 - rect.top;
          const sectionHeight = rect.height;
          const stepIndex = Math.min(
            Math.max(Math.floor((sectionScrolled / sectionHeight) * 5), 0),
            4
          );
          setActivePipelineStep(stepIndex);
        }
      }
    };
    window.addEventListener('scroll', handleScroll, { passive: true });
    handleScroll();
    return () => window.removeEventListener('scroll', handleScroll);
  }, []);

  // Search & Filter State
  const [searchQuery, setSearchQuery] = useState('');
  const [selectedDomain, setSelectedDomain] = useState('All Election Domains');
  const [verificationType, setVerificationType] = useState<VerificationType>('text');
  const [uploadedFile, setUploadedFile] = useState<File | null>(null);
  const [uploadedPreview, setUploadedPreview] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  // App & Feed State
  const [reports, setReports] = useState<ReportPayload[]>([]);
  const [loading, setLoading] = useState(false);
  const [feedError, setFeedError] = useState(false);
  const [feedNoticeDismissed, setFeedNoticeDismissed] = useState(false);
  const [userMenuOpen, setUserMenuOpen] = useState(false);
  const [hasSearched, setHasSearched] = useState(false);
  const [voiceNotice, setVoiceNotice] = useState<string | null>(null);
  const [activeServiceIdx, setActiveServiceIdx] = useState(1);
  const [activePrincipleIdx, setActivePrincipleIdx] = useState(1);

  const servicesList = [
    {
      id: 'statement',
      num: '01',
      title: 'Election Statement Fact-Check',
      subtitle: 'INEC Gazettes & Electoral Record Cross-Reference',
      description:
        'Cross-references electoral statements, candidate claims, and viral rumors against INEC gazettes, Electoral Act provisions, and official collation records.',
      bullets: [
        'RFC 8785 deterministic canonicalization',
        'Primary INEC & legal document grounding',
        'Authorised reviewer approval before publication',
      ],
      icon: FileSearch,
      tag: 'TEXT & SPEECHES',
      stat: 'Text',
      statLabel: 'Statements, quotes & speeches',
      actionLabel: 'Verify Statement',
      actionType: 'text' as VerificationType,
    },
    {
      id: 'forensics',
      num: '02',
      title: 'Election Media Claim Checks',
      subtitle: 'Claims in Images, Screenshots, Documents & Video',
      description:
        'Extracts the factual claims shown or spoken in screenshots, PDFs and videos, with page regions or timestamps, and checks each one against reviewed official evidence. It does not determine whether media is genuine, edited or AI-generated.',
      bullets: [
        'Claim extraction with page region or timestamp',
        'Each claim checked against approved evidence',
        'Human review before anything is published',
      ],
      icon: ImageIcon,
      tag: 'VISION & MULTIMODAL',
      stat: 'Claims',
      statLabel: 'Not an authenticity test',
      actionLabel: 'Analyze Media',
      actionType: 'media' as VerificationType,
    },
    {
      id: 'audio',
      num: '03',
      title: 'Election Voice Notes',
      subtitle: 'Regional Multilingual Speech Transcription',
      description:
        'Transcribes uploaded voice notes and audio recordings online and isolates the verifiable election claims, with timestamps. English is verified; other languages are experimental.',
      bullets: [
        'Online multilingual speech transcription',
        'Uploaded or recorded voice notes',
        'Timestamped claims sent for human review',
      ],
      icon: Radio,
      tag: 'AUDIO & VOICE',
      stat: 'English',
      statLabel: 'Verified voice language',
      actionLabel: 'Verify Voice Note',
      actionType: 'audio' as VerificationType,
    },
    {
      id: 'api',
      num: '04',
      title: 'Observer & Newsroom API',
      subtitle: 'Institutional Election Verification Infrastructure',
      description:
        'REST endpoints for election observation desks, newsrooms, and civic platforms to submit claims and read published, human-reviewed fact-checks.',
      bullets: [
        'Submission and published-report endpoints',
        'Integrity hashes for published reports',
        'Arbitrum anchoring of published reports',
      ],
      icon: Share2,
      tag: 'DEVELOPER INFRASTRUCTURE',
      stat: 'REST',
      statLabel: 'Published reports only',
      actionLabel: 'View API Reference',
      actionType: 'link' as VerificationType,
    },
  ];

  const principlesList = [
    {
      id: 'evidence',
      num: '01',
      tag: 'EVIDENTIARY RIGOR',
      title: 'Evidence Grounding',
      subtitle: 'Primary Documents & Archival Records Only',
      description:
        'Every published conclusion must cite official records or approved source documents. Anonymous or uncorroborated sources are not used as evidence.',
      stat: 'Cited',
      statLabel: 'Approved sources only',
      icon: ShieldCheck,
      actionLabel: 'Inspect Standards',
    },
    {
      id: 'correction',
      num: '02',
      tag: 'PROCEDURAL FAIRNESS',
      title: 'Right of Reply & Correction',
      subtitle: 'Transparent Revision History Trails',
      description:
        'Any subject of a fact-check can request a formal review. Updated reports publish append-only cryptographic version histories anchored on Arbitrum.',
      stat: 'Arbitrum L2',
      statLabel: 'Append-only version history',
      icon: CheckCircle2,
      actionLabel: 'Review Policy',
    },
    {
      id: 'abstention',
      num: '03',
      tag: 'INTEGRITY FIRST',
      title: 'Safe Abstention',
      subtitle: 'Zero Guesswork or Forced Verdicts',
      description:
        'When evidence is insufficient or contradictory, the claim is labelled as having insufficient evidence or sent to a human reviewer, rather than forcing a verdict.',
      stat: 'Abstain',
      statLabel: 'Not enough evidence is said plainly',
      icon: Lock,
      actionLabel: 'View Criteria',
    },
    {
      id: 'auditing',
      num: '04',
      tag: 'OPEN METHODOLOGY',
      title: 'Deterministic Auditing',
      subtitle: 'Offline Verification & RFC 8785 JSON',
      description:
        'Published reports are serialised as canonical RFC 8785 JSON, so anyone can recompute a report\'s integrity hash offline and compare it with the published one.',
      stat: 'RFC 8785',
      statLabel: 'Canonical Hash Standard',
      icon: FileText,
      actionLabel: 'Audit Specs',
    },
  ];

  const pipelineSteps = [
    {
      num: '01',
      phase: 'INGESTION',
      title: 'Omnichannel Ingestion',
      subtitle: 'Citizens, Web & API Submissions',
      description:
        SUBMISSIONS_OPEN
          ? 'Citizens, newsrooms, and civil observers submit statements, links, voice notes, screenshots, PDFs, or video clips through the web app or the API.'
          : 'Citizens, newsrooms, and civil observers will be able to submit statements, links, voice notes, screenshots, PDFs, or video clips. This is not open yet.',
      tag: 'Private, validated uploads',
      icon: Upload,
    },
    {
      num: '02',
      phase: 'TRIAGE',
      title: 'Atomic Claim Extraction',
      subtitle: 'Multimodal Disaggregation',
      description:
        'Extracts verifiable factual claims from rhetorical noise. Safely abstains if ambiguous or purely subjective opinion.',
      tag: 'Quotes checked against the source',
      icon: Cpu,
    },
    {
      num: '03',
      phase: 'RETRIEVAL',
      title: 'Evidentiary Retrieval',
      subtitle: 'Official Repositories & Archives',
      description:
        'Searches only source documents that an InfoTrust reviewer has approved, such as INEC notices, timetables and official records.',
      tag: 'Approved sources only',
      icon: FileSearch,
    },
    {
      num: '04',
      phase: 'REVIEW',
      title: 'Human Editorial Rigor',
      subtitle: 'Authorised Reviewer Approval',
      description:
        'Automated checks are only preliminary. An authorised InfoTrust reviewer checks the evidence and approves the finding before anything is published.',
      tag: 'Reviewer approval required',
      icon: UserCheck,
    },
    {
      num: '05',
      phase: 'ANCHOR',
      title: 'On-Chain Merkle Proof',
      subtitle: 'Arbitrum Commitment',
      description:
        'After approval, the published report (finding, citations, canonical RFC 8785 JSON) is hashed and the hash is anchored on Arbitrum. Each proof names its network (Arbitrum Sepolia test network or Arbitrum One).',
      tag: 'Arbitrum · RFC 8785',
      icon: Lock,
    },
  ];

  const verificationDomains = [
    'All Election Domains',
    'INEC Announcements & Schedules',
    'Polling Unit & BVAS Reports',
    'Result Sheets & Collation',
    'Voter Registration & PVCs',
    'Viral Election Rumors',
  ];

  const loadFeed = async () => {
    setLoading(true);
    try {
      const res = await fetchFeed();
      setReports(res.items);
      setFeedError(false);
      setFeedNoticeDismissed(false);
    } catch {
      // fetchFeed already falls back to cached data when it can, so reaching this
      // point means no trustworthy feed is available: say so instead of showing an
      // empty list that would read as "no published reports".
      setFeedError(true);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadFeed();
  }, []);

  // Refresh as soon as the connection comes back, replacing cached data.
  useEffect(() => {
    if (isOnline && usingCachedData) loadFeed();
  }, [isOnline]);

  // "Check claim" pressed mid-recording: transcribe, then check what was said.
  const checkWhenTranscribedRef = useRef(false);
  const handleSearchSubmit = async (
    e?: React.FormEvent,
    spoken?: string,
    { language, past }: { language?: QALanguage; past?: string } = {},
  ) => {
    if (e) e.preventDefault();
    if (spoken === undefined && past === undefined && (voicePhase === 'recording' || voicePhase === 'transcribing')) {
      checkWhenTranscribedRef.current = true;
      if (voicePhase === 'recording') stopListening();
      setVoiceNotice('Transcribing, then checking what you said…');
      return;
    }
    if (spoken === undefined && voicePhase === 'requesting') {
      stopListening(); // nothing recorded yet: check what was typed
      setVoiceNotice(null);
    }
    setHasSearched(true);
    setTimeout(() => {
      const resultsEl = document.getElementById('search-results-section');
      if (resultsEl) {
        resultsEl.scrollIntoView({ behavior: 'smooth' });
      }
    }, 100);

    const query = (spoken ?? past ?? searchQuery).trim();
    if (!query) {
      setSearchValidation('Enter a question or claim before checking. Empty searches are not sent.');
      setQaResponse(null);
      setQaError(null);
      return;
    }
    if (query.length < 3) {
      setSearchValidation('Enter at least 3 characters so the question can be understood.');
      setQaResponse(null);
      setQaError(null);
      return;
    }
    if (query.length > 1000) {
      setSearchValidation('Please shorten the question to 1,000 characters or fewer.');
      setQaResponse(null);
      setQaError(null);
      return;
    }
    await askQuestion(query, spoken !== undefined, language);
  };

  const askQuestion = async (query: string, aloud: boolean, language?: QALanguage) => {
    if (qaLoading) return; // one grounded request at a time; prevents duplicate submissions
    setQaRetry(null);
    showOffline(null);
    setNewerAnswer(null);
    setSearchValidation(null);
    setQaResponse(null);
    setQaError(null);
    setQaQuestion(query);

    // The capability endpoint is authoritative. If grounded answering is not
    // configured, do not send a request that is guaranteed to fail: explain the
    // honest deployment state and keep report search/human review available.
    if (qaAvailable === false) {
      setQaError(describeQaFailure({ code: 'QA_NOT_CONFIGURED', statusCode: 503 }));
      return;
    }

    const controller = new AbortController();
    qaAbortRef.current?.abort();
    qaAbortRef.current = controller;
    let didTimeout = false;
    const timer = window.setTimeout(() => {
      didTimeout = true;
      controller.abort();
    }, QA_SEARCH_TIMEOUT_MS);
    const slowTimer = window.setTimeout(() => setQaStillChecking(true), QA_STILL_CHECKING_MS);
    const savedTimer = window.setTimeout(async () => {
      const match = await savedAnswers.find(query);
      // Nothing to show, or the answer came, or the search was cleared, in the meantime.
      if (!match || qaAbortRef.current !== controller || controller.signal.aborted) return;
      showOffline({ question: query, match, kept: null, choice: null, state: 'checking' });
    }, QA_SHOW_SAVED_MS);

    setQaStillChecking(false);
    setQaLoading(true);
    try {
      const qa = await askQaAction({
        text: query,
        // The backend detects en/pcm/ha/yo/ig and answers in that language, unless
        // it could not tell and the person has just picked one.
        selected_language: language,
        entered_by: aloud ? 'voice' : 'keyboard',
        transcript_confirmed: aloud ? true : undefined,
      }, controller.signal);
      const early = offlineRef.current;
      const read = savedOnScreen(early);
      if (!saysSomethingNew(qa) && read) {
        showOffline({ ...early!, state: 'no-news' }); // the saved answer stays beside the reply
      } else {
        if (read) setNewerAnswer({ savedAt: read.savedAt, change: changeSince(read, qa) });
        showOffline(null);
      }
      setQaResponse(qa);
      if (qa.outcome === 'unavailable') setQaRetry({ query, aloud, language });
    } catch (err: any) {
      const cleared = controller.signal.aborted && !didTimeout;
      const early = offlineRef.current;
      if (early && !cleared) {
        // Already on the screen, perhaps with the person's yes or no: only the state changes.
        if (didTimeout || didNotArrive(err)) showOffline({ ...early, state: navigator.onLine ? 'unreachable' : 'offline' });
        else showOffline(savedOnScreen(early) ? { ...early, state: 'no-news' } : null);
      } else if (!cleared && (didTimeout || didNotArrive(err))) {
        const reply = await lookUpOffline(query);
        // Cleared, or another question asked, while the saved answers were read.
        if (qaAbortRef.current !== controller || (controller.signal.aborted && !didTimeout)) return;
        showOffline(reply);
      }
      if (didTimeout) {
        setQaError('This is taking too long, so we stopped waiting. No answer was guessed; please try again.');
        setQaRetry({ query, aloud, language });
      } else if (controller.signal.aborted) {
        // User cleared the search or left the page: no error banner.
      } else if (err?.statusCode === 429) {
        // 429 is actionable: tell the citizen how long to wait instead of showing
        // an opaque provider error.
        const retryAfter = Number.parseInt(String(err?.retryAfter ?? ''), 10);
        setQaError(
          Number.isFinite(retryAfter) && retryAfter > 0
            ? `Too many questions right now. Please try again in ${retryAfter} second${retryAfter === 1 ? '' : 's'}.`
            : 'Too many questions right now. Please wait a moment and try again.'
        );
      } else {
        setQaError(describeQaFailure(err));
        if (didNotArrive(err) || (err?.code !== 'QA_NOT_CONFIGURED' && (!err?.statusCode || err.statusCode >= 500))) setQaRetry({ query, aloud, language });
      }
      setQaResponse(null);
    } finally {
      window.clearTimeout(timer);
      window.clearTimeout(slowTimer);
      window.clearTimeout(savedTimer);
      if (qaAbortRef.current === controller) qaAbortRef.current = null;
      setQaLoading(false);
    }
  };

  const answered = qaResponse && ['answered', 'partially_answered'].includes(qaResponse.outcome) ? answerContent(qaResponse) : null;
  const translated = answered && isTranslated(answered) ? answered : null;

  const tryAgain = qaRetry && (
    <button
      type="button"
      onClick={() => askQuestion(qaRetry.query, qaRetry.aloud, qaRetry.language)}
      className="flex-shrink-0 min-h-6 text-xs text-emerald-700 hover:underline cursor-pointer font-medium"
    >
      Try again
    </button>
  );

  // What went wrong, with "Try again". Without internet, or beside a saved answer, the saved part says it.
  const qaExplained =
    Boolean(qaError) &&
    (!offlineReply || offlineReply.state === 'no-news' || (offlineReply.state === 'unreachable' && !savedOnScreen(offlineReply)));

  const submitRef = useRef(handleSearchSubmit);
  submitRef.current = handleSearchSubmit;

  const askPast = (question: string) => {
    setSearchQuery(question);
    void submitRef.current(undefined, undefined, { past: question });
  };
  useEffect(() => {
    if (askNow) askPast(askNow.question);
  }, [askNow]);

  const handleActionSubmit = () => {
    setClaimModalOpen(true);
  };

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files[0]) {
      const file = e.target.files[0];
      setUploadedFile(file);
      if (file.type.startsWith('image/')) {
        setUploadedPreview(URL.createObjectURL(file));
      } else {
        setUploadedPreview(null);
      }
      setSearchQuery((prev) => prev || `Verification request for: ${file.name}`);
    }
  };

  // Leaving the homepage mid-recording discards the recording: microphone off, nothing uploaded.
  const cancelVoiceRef = useRef(cancelListening);
  cancelVoiceRef.current = cancelListening;
  useEffect(() => () => cancelVoiceRef.current(), []);
  // Never leave a request in flight after leaving the portal.
  useEffect(() => () => qaAbortRef.current?.abort(), []);

  const handleMicClick = () => {
    if (voicePhase === 'transcribing') return; // aria-disabled: keeps keyboard focus on the button
    if (voicePhase === 'requesting') {
      stopListening(); // nothing recorded yet: this cancels
      setVoiceNotice(null);
      return;
    }
    if (isListening) {
      stopListening();
      setVoiceNotice('Transcribing online...');
    } else if (!isOnline) {
      setVoiceNotice(say(VOICE_NEEDS_INTERNET));
    } else {
      checkWhenTranscribedRef.current = false; // a cancelled recording never checks the next one
      setVoiceNotice('Recording... Speak your statement or claim, then press the microphone again to finish.');
      startListening(
        (transcript) => {
          setSearchQuery(transcript);
          setHasSearched(true);
          if (checkWhenTranscribedRef.current) {
            checkWhenTranscribedRef.current = false;
            setVoiceNotice(null);
            void submitRef.current(undefined, transcript);
            return;
          }
          setVoiceNotice(`"${transcript}"`);
          setTimeout(() => setVoiceNotice(null), 3000);
        },
        (error) => {
          checkWhenTranscribedRef.current = false;
          setVoiceNotice(String(error));
          setTimeout(() => setVoiceNotice(null), 3500);
        }
      );
    }
  };

  // Helper to detect platform from entered URL or claim text
  const detectPlatform = (val: string) => {
    const lower = val.toLowerCase();
    if (lower.includes('youtube.com') || lower.includes('youtu.be')) {
      return { name: 'YouTube', color: 'bg-red-50 text-red-700 border-red-200' };
    }
    if (lower.includes('twitter.com') || lower.includes('x.com')) {
      return { name: 'X / Twitter', color: 'bg-neutral-100 text-neutral-900 border-neutral-300' };
    }
    if (lower.includes('facebook.com') || lower.includes('fb.watch')) {
      return { name: 'Facebook', color: 'bg-blue-50 text-blue-700 border-blue-200' };
    }
    if (lower.includes('instagram.com')) {
      return { name: 'Instagram', color: 'bg-pink-50 text-pink-700 border-pink-200' };
    }
    if (lower.includes('whatsapp.com') || lower.includes('wa.me')) {
      return { name: 'WhatsApp', color: 'bg-emerald-50 text-emerald-700 border-emerald-200' };
    }
    if (lower.includes('tiktok.com')) {
      return { name: 'TikTok', color: 'bg-neutral-900 text-white border-neutral-800' };
    }
    if (lower.includes('t.me') || lower.includes('telegram.org')) {
      return { name: 'Telegram', color: 'bg-sky-50 text-sky-700 border-sky-200' };
    }
    if (lower.includes('reddit.com')) {
      return { name: 'Reddit', color: 'bg-orange-50 text-orange-700 border-orange-200' };
    }
    if (lower.includes('linkedin.com')) {
      return { name: 'LinkedIn', color: 'bg-blue-50 text-blue-800 border-blue-200' };
    }
    if (lower.includes('reuters.com')) {
      return { name: 'Reuters', color: 'bg-amber-50 text-amber-800 border-amber-200' };
    }
    if (lower.includes('bbc.com') || lower.includes('bbc.co.uk')) {
      return { name: 'BBC News', color: 'bg-red-50 text-red-900 border-red-200' };
    }
    if (lower.startsWith('http://') || lower.startsWith('https://')) {
      return { name: 'Web Source', color: 'bg-emerald-50 text-emerald-800 border-emerald-200' };
    }
    return null;
  };

  const detectedPlatform = detectPlatform(searchQuery);

  const handleSelectPlatform = (platformName: string) => {
    setVerificationType('link');
    setUploadedFile(null);
    setUploadedPreview(null);
    setSearchQuery('');
    const inputEl = document.getElementById('search-input');
    if (inputEl) {
      inputEl.focus();
      inputEl.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
  };

  const handlePasteLink = async () => {
    try {
      if (navigator.clipboard && navigator.clipboard.readText) {
        const text = await navigator.clipboard.readText();
        if (text) {
          setVerificationType('link');
          setSearchQuery(text);
          setHasSearched(true);
        }
      }
    } catch {
      // Clipboard permission or fallback
    }
  };

  const scrollToSection = (id: string) => {
    setMobileMenuOpen(false);
    const element = document.getElementById(id);
    if (element) {
      element.scrollIntoView({ behavior: 'smooth' });
    }
  };

  const filteredReports = reports.filter((r) => {
    const matchesDomain =
      selectedDomain === 'All Election Domains' ||
      r.claim.toLowerCase().includes(selectedDomain.toLowerCase()) ||
      r.summary.toLowerCase().includes(selectedDomain.toLowerCase()) ||
      (r.context && r.context.toLowerCase().includes(selectedDomain.toLowerCase()));

    if (!searchQuery.trim()) return matchesDomain;

    const q = searchQuery.toLowerCase();
    const matchesQuery =
      r.claim.toLowerCase().includes(q) ||
      r.summary.toLowerCase().includes(q) ||
      r.label.toLowerCase().includes(q);

    return matchesDomain && matchesQuery;
  });

  return (
    <div className="min-h-screen flex flex-col justify-between bg-[#fafafa] font-sans">
      {/* WCAG Skip-to-content Link */}
      <a href="#search-input" className="skip-to-content">
        Skip to claim search
      </a>

      {/* Screen Reader ARIA Live Region */}
      <div className="sr-only" aria-live="polite" aria-atomic="true">
        {voicePhase === 'transcribing'
          ? 'Recording stopped. Transcribing your claim.'
          : voicePhase === 'requesting'
          ? 'Waiting for microphone permission.'
          : isListening
          ? 'Microphone active. Speak your claim.'
          : loading
          ? 'Searching verified registry...'
          : hasSearched
          ? `${filteredReports.length} reports found.`
          : ''}
      </div>

      {/* =========================================================================
          FLOATING HEADER ON SCROLL (Glassy brand emerald background, high-contrast links)
          ========================================================================= */}
      {isScrolled && (
        <div className="fixed top-3 sm:top-4 inset-x-0 z-50 px-4 sm:px-8 lg:px-12 max-w-7xl mx-auto pointer-events-auto transition-all duration-300 animate-in fade-in slide-in-from-top-3 w-full">
          <div className="bg-emerald-950/95 backdrop-blur-md rounded-2xl lg:rounded-full border border-emerald-500/30 shadow-2xl py-2.5 sm:py-3 px-5 sm:px-8 flex items-center justify-between text-white">
            
            {/* Left: Brand Monogram & Wordmark (Inverted for emerald background) */}
            <div
              onClick={() => {
                window.scrollTo({ top: 0, behavior: 'smooth' });
              }}
              className="flex items-center gap-2 cursor-pointer group flex-shrink-0"
              role="link"
              tabIndex={0}
              aria-label="infoTrust Home"
              onKeyDown={(e) => {
                if (e.key === 'Enter') {
                  window.scrollTo({ top: 0, behavior: 'smooth' });
                }
              }}
            >
              <InfoTrustLogo size="sm" showWordmark={true} inverted={true} />
            </div>

            {/* Center Navigation Links: Smooth Scroll */}
            <nav aria-label="Floating Navigation" className="hidden lg:flex items-center gap-7 text-xs font-semibold tracking-wide uppercase">
              <button
                onClick={() => scrollToSection('why-us')}
                className="text-emerald-100/90 hover:text-white transition-colors cursor-pointer"
              >
                Why Us
              </button>
              <button
                onClick={() => scrollToSection('services')}
                className="text-emerald-100/90 hover:text-white transition-colors cursor-pointer"
              >
                Services
              </button>
              <button
                onClick={() => scrollToSection('how-it-works')}
                className="text-emerald-100/90 hover:text-white transition-colors cursor-pointer"
              >
                How It Works
              </button>
              <button
                onClick={() => scrollToSection('audit-proofs')}
                className="text-emerald-100/90 hover:text-white transition-colors cursor-pointer"
              >
                {say('Audit Proofs')}
              </button>
              <button
                onClick={() => scrollToSection('transparency')}
                className="text-emerald-100/90 hover:text-white transition-colors cursor-pointer"
              >
                {say('Transparency')}
              </button>
            </nav>

            {/* Right Action Buttons */}
            <div className="flex items-center gap-3 text-xs flex-shrink-0">
              {/* Desktop Only Actions: Accessibility, Submit, Sign In/Profile */}
              <div className="hidden lg:flex items-center gap-3">
                {/* Accessibility Launcher */}
                {onOpenA11y && (
                  <button
                    onClick={onOpenA11y}
                    className="p-2 rounded-full hover:bg-emerald-900/60 text-emerald-200 hover:text-white transition-colors cursor-pointer"
                    title="Accessibility Preferences"
                    aria-label="Accessibility preferences"
                  >
                    <Eye className="w-4 h-4" />
                  </button>
                )}

                {/* Submit Claim Button */}
                {SUBMISSIONS_OPEN && (
                <button
                  onClick={handleActionSubmit}
                  className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full border border-emerald-500/40 hover:bg-emerald-900/60 text-white font-semibold transition-all cursor-pointer"
                >
                  <Plus className="w-3.5 h-3.5" />
                  <span>Submit Claim</span>
                </button>
                )}

                {/* Sign In / User Profile */}
                {currentUser.subject === 'anonymous' ? (
                  <button
                    onClick={() => onOpenAuth('general')}
                    className="px-5 py-2 rounded-full bg-white hover:bg-neutral-100 text-emerald-950 font-bold text-xs uppercase tracking-wider transition-all shadow-md cursor-pointer"
                  >
                    Sign In
                  </button>
                ) : (
                  <div className="relative">
                    <button
                      onClick={() => setUserMenuOpen(!userMenuOpen)}
                      className="w-8 h-8 rounded-full bg-emerald-500 text-emerald-950 text-xs font-bold flex items-center justify-center shadow-xs cursor-pointer hover:ring-2 hover:ring-white transition-all"
                      aria-label={`User profile for ${displayName}`}
                      aria-expanded={userMenuOpen}
                    >
                      {displayName.charAt(0).toUpperCase()}
                    </button>

                    {userMenuOpen && (
                      <div className="absolute right-0 mt-2 w-56 rounded-2xl bg-white text-neutral-900 shadow-2xl border border-neutral-200 py-2.5 z-50 text-xs animate-in fade-in zoom-in-95 duration-100">
                        <div className="px-4 py-2 border-b border-neutral-100">
                          <div className="font-semibold text-neutral-900 truncate" title={displayName}>{displayName}</div>
                          <div className="text-[11px] text-emerald-700 font-mono uppercase mt-0.5">
                            {currentUser.role.replace('_', ' ')}
                          </div>
                        </div>
                        <div className="py-1">
                          {SUBMISSIONS_OPEN && (
                          <button
                            onClick={() => {
                              setUserMenuOpen(false);
                              handleActionSubmit();
                            }}
                            className="w-full text-left px-4 py-2 hover:bg-neutral-50 font-medium text-neutral-800 flex items-center gap-2 cursor-pointer"
                          >
                            <Plus className="w-4 h-4 text-emerald-700" />
                            <span>Submit Claim</span>
                          </button>
                          )}
                          <button
                            onClick={() => {
                              setUserMenuOpen(false);
                              onOpenWorkspace();
                            }}
                            className="w-full text-left px-4 py-2 hover:bg-neutral-50 font-medium text-neutral-800 flex items-center gap-2 cursor-pointer"
                          >
                            <LayoutGrid className="w-4 h-4 text-neutral-500" />
                            <span>Workspace Desk</span>
                          </button>
                        </div>
                        <div className="border-t border-neutral-100 pt-1">
                          <button
                            onClick={() => {
                              setUserMenuOpen(false);
                              logout();
                            }}
                            className="w-full text-left px-4 py-2 text-rose-600 hover:bg-rose-50 font-medium cursor-pointer"
                          >
                            Sign Out
                          </button>
                        </div>
                      </div>
                    )}
                  </div>
                )}
              </div>

              {/* Mobile Hamburger menu: ONLY button in header on mobile! */}
              <button
                onClick={() => setMobileMenuOpen(true)}
                className="lg:hidden p-1.5 rounded-lg text-emerald-200 hover:text-white hover:bg-emerald-900/60 cursor-pointer"
                aria-label="Open mobile navigation"
              >
                <Menu className="w-5 h-5" />
              </button>
            </div>

          </div>
        </div>
      )}

      {/* =========================================================================
          HERO & MEDIA CAROUSEL WRAPPER: Both fit inside the same initial 100vh fold
          ========================================================================= */}
      <main id="main-content">
      <div className="relative w-full min-h-screen lg:h-screen lg:max-h-screen flex flex-col justify-between text-white overflow-hidden shadow-md">
        {/* Realistic Background Image (owner-confirmed redistribution rights, 2026-12-12) */}
        <div className="absolute inset-0 z-0">
          <img
            src="/hero_bg.jpg"
            alt="Nigerian election observers and citizens verifying electoral information at a polling unit"
            className="w-full h-full object-cover object-center filter brightness-95"
          />
          {/* Authentic Emerald / Forest Green Tint Overlay */}
          <div className="absolute inset-0 bg-gradient-to-r from-emerald-950/92 via-emerald-900/82 to-emerald-950/88 mix-blend-multiply" />
          <div className="absolute inset-0 bg-emerald-900/40" />
        </div>

        {/* ----------------- Top Navigation Bar (Overlaid on Hero) ----------------- */}
        <header
          role="banner"
          className="relative z-30 w-full border-b border-white/15 select-none flex-shrink-0"
        >
          <div className="max-w-7xl mx-auto px-4 sm:px-8 lg:px-12 w-full flex items-center justify-between py-3 sm:py-3.5">
            {/* Left: Brand Monogram & Wordmark */}
            <div
              onClick={() => {
                setSearchQuery('');
                setHasSearched(false);
              }}
              className="flex items-center gap-2 cursor-pointer group"
              role="link"
              tabIndex={0}
              aria-label="infoTrust Home"
              onKeyDown={(e) => {
                if (e.key === 'Enter') {
                  setSearchQuery('');
                  setHasSearched(false);
                }
              }}
            >
              <InfoTrustLogo size="sm" showWordmark={true} inverted={true} />
            </div>

            {/* Center Navigation Links: Smooth Scroll Anchor Links */}
            <nav aria-label="Landing Page Navigation" className="hidden lg:flex items-center gap-7 text-xs font-semibold tracking-wide uppercase">
              <button
                onClick={() => scrollToSection('why-us')}
                className="text-white/80 hover:text-white transition-colors cursor-pointer"
              >
                Why Us
              </button>
              <button
                onClick={() => scrollToSection('services')}
                className="text-white/80 hover:text-white transition-colors cursor-pointer"
              >
                Services
              </button>
              <button
                onClick={() => scrollToSection('how-it-works')}
                className="text-white/80 hover:text-white transition-colors cursor-pointer"
              >
                How It Works
              </button>
              <button
                onClick={() => scrollToSection('audit-proofs')}
                className="text-white/80 hover:text-white transition-colors cursor-pointer"
              >
                {say('Audit Proofs')}
              </button>
              <button
                onClick={() => scrollToSection('transparency')}
                className="text-white/80 hover:text-white transition-colors cursor-pointer"
              >
                {say('Transparency')}
              </button>
            </nav>

            {/* Right Action Buttons */}
            <div className="flex items-center gap-3 text-xs">
              {/* Desktop-Only Action Buttons: Accessibility, Submit Claim, Sign In / Profile */}
              <div className="hidden lg:flex items-center gap-3">
                {/* Accessibility Launcher */}
                {onOpenA11y && (
                  <button
                    onClick={onOpenA11y}
                    className="p-2 rounded-md hover:bg-white/15 text-white/90 hover:text-white transition-colors cursor-pointer"
                    title="Accessibility Preferences"
                    aria-label="Accessibility preferences"
                  >
                    <Eye className="w-4 h-4" />
                  </button>
                )}

                {/* Submit Claim Button */}
                {SUBMISSIONS_OPEN && (
                <button
                  onClick={handleActionSubmit}
                  className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-md border border-white/40 hover:bg-white/10 text-white font-semibold transition-all cursor-pointer"
                >
                  <Plus className="w-3.5 h-3.5" />
                  <span>Submit Claim</span>
                </button>
                )}

                {/* Login / User Profile Pill Button */}
                {currentUser.subject === 'anonymous' ? (
                  <button
                    onClick={() => onOpenAuth('general')}
                    className="px-5 py-2 rounded-md bg-white hover:bg-neutral-100 text-emerald-950 font-bold text-xs uppercase tracking-wider transition-all shadow-md cursor-pointer"
                  >
                    Sign In
                  </button>
                ) : (
                  <div className="relative">
                    <button
                      onClick={() => setUserMenuOpen(!userMenuOpen)}
                      className="flex items-center gap-2 p-1 rounded-full bg-white/20 hover:bg-white/30 transition-all cursor-pointer"
                      aria-label={`User menu for ${displayName}`}
                      aria-expanded={userMenuOpen}
                    >
                      <div className="w-7 h-7 rounded-full bg-white text-emerald-900 text-xs font-bold flex items-center justify-center shadow-xs">
                        {displayName.charAt(0).toUpperCase()}
                      </div>
                    </button>

                    {userMenuOpen && (
                      <div className="absolute right-0 mt-2 w-56 rounded-2xl bg-white text-neutral-900 shadow-2xl border border-neutral-200 py-2.5 z-50 text-xs animate-in fade-in zoom-in-95 duration-100">
                        <div className="px-4 py-2 border-b border-neutral-100">
                          <div className="font-semibold text-neutral-900 truncate" title={displayName}>{displayName}</div>
                          <div className="text-[11px] text-emerald-700 font-mono uppercase mt-0.5">
                            {currentUser.role.replace('_', ' ')}
                          </div>
                        </div>

                        <div className="py-1">
                          {SUBMISSIONS_OPEN && (
                          <button
                            onClick={() => {
                              setUserMenuOpen(false);
                              handleActionSubmit();
                            }}
                            className="w-full text-left px-4 py-2 hover:bg-neutral-50 font-medium text-neutral-800 flex items-center gap-2 cursor-pointer"
                          >
                            <Plus className="w-4 h-4 text-emerald-700" />
                            <span>Submit Claim</span>
                          </button>
                          )}
                          <button
                            onClick={() => {
                              setUserMenuOpen(false);
                              onOpenWorkspace();
                            }}
                            className="w-full text-left px-4 py-2 hover:bg-neutral-50 font-medium text-neutral-800 flex items-center gap-2 cursor-pointer"
                          >
                            <LayoutGrid className="w-4 h-4 text-neutral-500" />
                            <span>Workspace Desk</span>
                          </button>
                        </div>

                        <div className="border-t border-neutral-100 pt-1">
                          <button
                            onClick={() => {
                              setUserMenuOpen(false);
                              logout();
                            }}
                            className="w-full text-left px-4 py-2 text-rose-600 hover:bg-rose-50 font-medium cursor-pointer"
                          >
                            Sign Out
                          </button>
                        </div>
                      </div>
                    )}
                  </div>
                )}
              </div>

              {/* Mobile Hamburger Button: ONLY button visible in mobile header */}
              <button
                onClick={() => setMobileMenuOpen(!mobileMenuOpen)}
                className="lg:hidden p-2 rounded-lg bg-white/15 text-white hover:bg-white/25 transition-colors cursor-pointer"
                aria-label="Toggle mobile menu"
              >
                {mobileMenuOpen ? <X className="w-5 h-5" /> : <Menu className="w-5 h-5" />}
              </button>
            </div>
          </div>
        </header>

        {/* ----------------- Mobile Slide-Over Drawer for Public Page ----------------- */}
        {mobileMenuOpen && (
          <div
            role="dialog"
            aria-modal="true"
            aria-label="Mobile Navigation Menu"
            className="lg:hidden fixed inset-0 z-50 bg-neutral-950/70 backdrop-blur-sm animate-in fade-in duration-150"
          >
            <div
              ref={mobileDrawerRef}
              className="absolute top-0 right-0 w-80 max-w-[85vw] h-full bg-white text-neutral-900 shadow-2xl p-6 flex flex-col justify-between overflow-y-auto"
            >
              <div className="space-y-6">
                <div className="flex items-center justify-between pb-4 border-b border-neutral-100">
                  <InfoTrustLogo size="sm" showWordmark={true} />
                  <button
                    onClick={() => setMobileMenuOpen(false)}
                    className="p-1.5 rounded-lg text-neutral-500 hover:bg-neutral-100 cursor-pointer"
                    aria-label="Close menu"
                  >
                    <X className="w-5 h-5" />
                  </button>
                </div>

                <nav className="flex flex-col gap-2.5 text-sm font-semibold uppercase tracking-wider text-neutral-700">
                  <button
                    onClick={() => scrollToSection('why-us')}
                    className="text-left py-2 hover:text-emerald-700 cursor-pointer"
                  >
                    Why Us
                  </button>
                  <button
                    onClick={() => scrollToSection('services')}
                    className="text-left py-2 hover:text-emerald-700 cursor-pointer"
                  >
                    Services
                  </button>
                  <button
                    onClick={() => scrollToSection('how-it-works')}
                    className="text-left py-2 hover:text-emerald-700 cursor-pointer"
                  >
                    How It Works
                  </button>
                  <button
                    onClick={() => scrollToSection('audit-proofs')}
                    className="text-left py-2 hover:text-emerald-700 cursor-pointer"
                  >
                    {say('Audit Proofs')}
                  </button>
                  <button
                    onClick={() => scrollToSection('transparency')}
                    className="text-left py-2 hover:text-emerald-700 cursor-pointer"
                  >
                    {say('Transparency')}
                  </button>
                </nav>
              </div>

              {/* All Action Buttons Consolidated in the Mobile Menu */}
              <div className="space-y-3 pt-6 border-t border-neutral-100">
                {/* Accessibility Preferences in Mobile Menu */}
                {onOpenA11y && (
                  <button
                    onClick={() => {
                      setMobileMenuOpen(false);
                      onOpenA11y();
                    }}
                    className="w-full py-2.5 px-4 rounded-xl border border-emerald-200/90 bg-emerald-50/70 hover:bg-emerald-100 text-emerald-950 font-semibold text-xs flex items-center justify-center gap-2 transition-colors cursor-pointer"
                  >
                    <Eye className="w-4 h-4 text-emerald-700" />
                    <span>Accessibility Preferences</span>
                  </button>
                )}

                {/* Submit Claim in Mobile Menu */}
                {SUBMISSIONS_OPEN && (
                <button
                  onClick={() => {
                    setMobileMenuOpen(false);
                    handleActionSubmit();
                  }}
                  className="w-full py-2.5 px-4 rounded-xl border border-neutral-300 font-semibold text-xs flex items-center justify-center gap-2 hover:bg-neutral-50 transition-colors cursor-pointer"
                >
                  <Plus className="w-4 h-4 text-emerald-700" />
                  <span>Submit Claim</span>
                </button>
                )}

                {/* Sign In / Open Workspace in Mobile Menu */}
                {currentUser.subject === 'anonymous' ? (
                  <button
                    onClick={() => {
                      setMobileMenuOpen(false);
                      onOpenAuth('general');
                    }}
                    className="w-full py-2.5 px-4 rounded-xl bg-emerald-700 hover:bg-emerald-800 text-white font-semibold text-xs flex items-center justify-center gap-2 transition-colors cursor-pointer shadow-xs"
                  >
                    <span>Sign In</span>
                  </button>
                ) : (
                  <>
                    <button
                      onClick={() => {
                        setMobileMenuOpen(false);
                        onOpenWorkspace();
                      }}
                      className="w-full py-2.5 px-4 rounded-xl bg-neutral-900 hover:bg-neutral-800 text-white font-semibold text-xs flex items-center justify-center gap-2 transition-colors cursor-pointer shadow-xs"
                    >
                      <span>Open Workspace</span>
                    </button>
                    <button
                      onClick={() => {
                        setMobileMenuOpen(false);
                        logout();
                      }}
                      className="w-full py-2 px-4 rounded-xl border border-rose-200 text-rose-600 font-semibold text-xs flex items-center justify-center gap-2 hover:bg-rose-50 transition-colors cursor-pointer"
                    >
                      <span>Sign Out</span>
                    </button>
                  </>
                )}
              </div>
            </div>
          </div>
        )}

        {/* ----------------- Hero Typography & Docked Search Card ----------------- */}
        <div className="relative z-20 max-w-7xl mx-auto px-4 sm:px-8 lg:px-12 w-full my-auto py-4 sm:py-6 space-y-6 sm:space-y-8 lg:space-y-10">
          <div className="max-w-3xl space-y-3 sm:space-y-4 select-none">
            <p className="text-xs sm:text-sm text-emerald-200/90 font-medium tracking-wide truncate max-w-full">
              <span className="block sm:hidden truncate">{say('Nigerian election verification & integrity')}</span>
              <span className="hidden sm:inline">{say('Nigerian election verification, INEC record grounding & cryptographic integrity')}</span>
            </p>
            <h1 className="text-2xl sm:text-4xl lg:text-5xl font-extrabold tracking-tight text-white leading-tight uppercase font-sans mt-3 sm:mt-4">
              PROTECT THE VOTE. <br />
              <span className="text-white drop-shadow-md">{say('VERIFY ANY ELECTION CLAIM')}</span>
            </h1>
          </div>

          {/* Universal Simplified Verification & Claim Ingestion Bar */}
          <div className="bg-white rounded-2xl md:rounded-3xl shadow-2xl border border-white/20 text-neutral-900 overflow-hidden mt-6 sm:mt-8">
            <form onSubmit={handleSearchSubmit} role="search" className="flex items-center p-2 sm:p-2.5 gap-2 sm:gap-3">
              {/* Hidden file input for multi-media upload in many formats */}
              <input
                type="file"
                ref={fileInputRef}
                onChange={handleFileChange}
                accept="image/*,video/*,audio/*,.pdf,.doc,.docx,.txt"
                className="hidden"
                id="universal-media-upload"
              />

              {/* Upload Multi-Media Button (+ Icon) */}
              {SUBMISSIONS_OPEN && (
              <button
                type="button"
                onClick={() => fileInputRef.current?.click()}
                className="flex items-center justify-center w-10 h-10 sm:w-11 sm:h-11 rounded-xl sm:rounded-2xl bg-neutral-100 hover:bg-emerald-50 text-neutral-600 hover:text-emerald-800 transition-all cursor-pointer flex-shrink-0 group"
                title="Upload media (Image, Video, Audio note, Document)"
                aria-label="Upload any media (image, video, audio, document)"
              >
                <Plus className="w-5 h-5 group-hover:rotate-90 group-hover:scale-110 transition-transform text-neutral-700" />
              </button>
              )}

              {/* Input Area (Text, Pasted Link, or Media Context) */}
              <div className="flex-1 flex items-center gap-2 min-w-0">
                {/* Uploaded File Chip */}
                {uploadedFile && (
                  <div className="flex items-center gap-1.5 bg-emerald-50 text-emerald-900 border border-emerald-200 px-2.5 py-1 rounded-xl text-xs font-medium flex-shrink-0 animate-in fade-in">
                    {uploadedFile.type.startsWith('image/') ? (
                      uploadedPreview ? (
                        <img src={uploadedPreview} alt="Preview" className="w-4 h-4 rounded object-cover" />
                      ) : (
                        <ImageIcon className="w-3.5 h-3.5 text-emerald-700" />
                      )
                    ) : uploadedFile.type.startsWith('video/') ? (
                      <Video className="w-3.5 h-3.5 text-emerald-700" />
                    ) : uploadedFile.type.startsWith('audio/') ? (
                      <Radio className="w-3.5 h-3.5 text-emerald-700" />
                    ) : (
                      <FileText className="w-3.5 h-3.5 text-emerald-700" />
                    )}
                    <span className="max-w-[120px] sm:max-w-[200px] truncate">{uploadedFile.name}</span>
                    <button
                      type="button"
                      onClick={() => {
                        setUploadedFile(null);
                        setUploadedPreview(null);
                      }}
                      className="text-emerald-700 hover:text-emerald-950 p-0.5 cursor-pointer"
                      aria-label="Remove attached file"
                    >
                      <X className="w-3 h-3" />
                    </button>
                  </div>
                )}

                {/* Auto-detected platform badge if link is detected */}
                {detectedPlatform && !uploadedFile && (
                  <span className={`text-[10px] font-bold px-2 py-0.5 rounded-md border ${detectedPlatform.color} hidden sm:inline-flex items-center flex-shrink-0 animate-in fade-in`}>
                    {detectedPlatform.name}
                  </span>
                )}

                {/* Fixed-height slot: while voice input runs, the live waveform takes the input's
                    place in the same box, so the bar never changes size. */}
                <div className="relative flex-1 min-w-0 h-8 flex items-center">
                <input
                  id="search-input"
                  type="text"
                  maxLength={1000}
                  aria-label="Ask a question about Nigerian elections or paste a claim to check"
                  aria-invalid={searchValidation ? true : undefined}
                  aria-describedby={searchValidation ? 'search-help search-validation' : 'search-help'}
                  value={searchQuery}
                  onChange={(e) => {
                    const val = e.target.value;
                    setSearchQuery(val);
                    if (val.trim().length > 0) setHasSearched(true);
                  }}
                  placeholder={
                    uploadedFile
                      ? 'Add claim text or context for this file...'
                      : say('Ask anything about Nigerian elections, voter education or electoral procedures — or paste a claim/link to check...')
                  }
                  readOnly={voicePhase !== 'idle'}
                  aria-hidden={voicePhase !== 'idle' ? true : undefined}
                  tabIndex={voicePhase !== 'idle' ? -1 : undefined}
                  className={`w-full text-xs sm:text-sm font-semibold text-neutral-900 placeholder-neutral-400 focus:outline-none focus:ring-0 border-0 ring-0 shadow-none bg-transparent ${
                    voicePhase !== 'idle' ? 'invisible' : ''
                  }`}
                />
                {voicePhase !== 'idle' && (
                  <VoiceWave
                    variant="inline"
                    height={28}
                    testId="hero-voice-wave"
                    phase={voicePhase}
                    getLevel={getVoiceLevel}
                    className="absolute inset-0"
                  />
                )}
                </div>

                {/* Clear input button */}
                {searchQuery && voicePhase === 'idle' && (
                  <button
                    type="button"
                    onClick={() => {
                      setSearchQuery('');
                      setHasSearched(false);
                    }}
                    className="p-1 rounded-full text-neutral-500 hover:text-neutral-700 transition-colors cursor-pointer flex-shrink-0"
                    aria-label="Clear query"
                  >
                    <X className="w-4 h-4" />
                  </button>
                )}

                {/* Speech mic button */}
                <button
                  type="button"
                  onClick={handleMicClick}
                  aria-disabled={voicePhase === 'transcribing' ? true : undefined}
                  aria-pressed={voicePhase === 'recording' || voicePhase === 'requesting'}
                  className={`p-1.5 sm:p-2 rounded-full cursor-pointer transition-colors flex-shrink-0 aria-disabled:cursor-wait aria-disabled:opacity-60 ${
                    isListening
                      ? 'bg-emerald-100 text-emerald-800'
                      : 'hover:bg-neutral-100 text-neutral-500 hover:text-neutral-700'
                  }`}
                  title="Voice input (online transcription)"
                  aria-label={
                    voicePhase === 'transcribing'
                      ? 'Transcribing your recording'
                      : isListening
                      ? 'Stop recording and transcribe'
                      : 'Voice search input (online)'
                  }
                >
                  <Mic className="w-4 h-4" />
                </button>
              </div>

              {/* Action CTA Button */}
              <button
                type="submit"
                disabled={qaLoading}
                aria-busy={qaLoading}
                className="py-2.5 sm:py-3 px-5 sm:px-6 bg-emerald-700 hover:bg-emerald-800 disabled:opacity-70 disabled:cursor-wait text-white font-extrabold text-xs sm:text-sm uppercase tracking-wider rounded-xl sm:rounded-2xl transition-all cursor-pointer flex items-center justify-center gap-2 shadow-xs flex-shrink-0"
              >
                <span>{qaLoading ? 'CHECKING…' : 'CHECK CLAIM'}</span>
                <Search className="w-4 h-4" />
              </button>
            </form>
          </div>

          {/* Make the two supported actions explicit without splitting the input. */}
          <p id="search-help" className="mt-2.5 text-center text-[11px] sm:text-xs text-emerald-100/90">
            <strong className="font-semibold text-white">Ask questions.</strong> {say('Get evidence-backed answers with sources.')} <span className="text-emerald-200/80">{say('Or paste a claim to verify.')}</span>
          </p>
          <p className="mt-1 text-center">
            <button
              type="button"
              onClick={onOpenPastQuestions}
              className="inline-flex min-h-9 items-center gap-1.5 rounded-lg px-2 text-xs font-semibold text-white underline underline-offset-2 hover:text-emerald-100 cursor-pointer"
            >
              <History className="w-3.5 h-3.5" aria-hidden="true" />
              My past questions
            </button>
          </p>
          {isOnline && !qaLoading && !offlineReply && <WaitingNotice onAsk={askPast} onOpenPastQuestions={onOpenPastQuestions} />}

          {/* Honest deployment state: do not let a citizen type a full question and
              only then discover that grounded answering is not configured. */}
          {qaAvailable === false && (
            <div
              role="status"
              data-testid="qa-unavailable-notice"
              className="mt-3 rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-xs text-amber-950 flex items-start gap-2"
            >
              <AlertTriangle className="w-4 h-4 mt-0.5 shrink-0 text-amber-700" aria-hidden="true" />
              <p>
                <strong>{say('Grounded answers are not configured on this deployment.')}</strong>{' '}
                {SUBMISSIONS_OPEN
                  ? say('You can still search published reports below, or submit a claim for human review. No answer will be guessed.')
                  : say('You can still search published reports below. No answer will be guessed.')}
              </p>
            </div>
          )}

          {/* Voice Feedback Banner */}
          {voiceNotice && (
            <div
              className="mt-2 text-xs bg-emerald-50 text-emerald-900 border border-emerald-200 rounded-xl px-4 py-1.5 flex items-center justify-between"
              role="status"
            >
              <div className="flex items-center gap-2">
                <span className="w-2 h-2 rounded-full bg-emerald-600 animate-ping" />
                <span>{voiceNotice}</span>
              </div>
              <button
                onClick={() => setVoiceNotice(null)}
                className="text-emerald-700 p-0.5"
                aria-label="Dismiss notice"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
          )}
        </div>

        {/* ----------------- Media Logos Carousel: Docked in the same 100vh ----------------- */}
        <div className="relative z-30 w-full flex-shrink-0">
          <MediaLogosCarousel onSelectPlatform={handleSelectPlatform} />
        </div>
      </div>

      {/* =========================================================================
          FEED STATUS: a non-blocking, contextual notice. A data-source failure must
          never displace the site header/hero or read as "the whole product is down".
          ========================================================================= */}
      {feedError && !loading && !feedNoticeDismissed && (
        <section
          role="alert"
          data-testid="section-error"
          aria-labelledby="feed-unavailable-title"
          className="max-w-7xl mx-auto px-4 sm:px-8 lg:px-12 w-full mt-6 animate-in fade-in duration-200"
        >
          <div className="flex flex-col sm:flex-row sm:items-start gap-4 rounded-2xl border border-amber-300/90 bg-amber-50 p-4 sm:p-5 text-amber-950 shadow-xs">
            <span aria-hidden="true" className="flex h-9 w-9 flex-shrink-0 items-center justify-center rounded-xl bg-amber-100 text-amber-800">
              <AlertTriangle className="h-5 w-5" />
            </span>
            <div className="min-w-0 flex-1">
              <h2 id="feed-unavailable-title" className="text-sm sm:text-base font-extrabold tracking-tight">
                Published reports are temporarily unavailable
              </h2>
              <p className="mt-1 text-xs sm:text-sm leading-relaxed">
                We could not load the published-report feed. This is a connection or server problem — it is not evidence
                that no reports exist. Search, claim submission and the verification workspace still work.
              </p>
              <p className="mt-1 text-[11px] sm:text-xs text-amber-900/80">
                {isOnline
                  ? 'Saved reports can still appear after an automatic retry.'
                  : 'You appear to be offline. Previously saved reports are used when available.'}
              </p>
              <div className="mt-3 flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={() => void loadFeed()}
                  disabled={loading}
                  className="rounded-lg bg-emerald-800 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-900 disabled:cursor-wait disabled:opacity-70 cursor-pointer"
                >
                  {loading ? 'Retrying…' : 'Try again'}
                </button>
                <button
                  type="button"
                  onClick={() => setFeedNoticeDismissed(true)}
                  className="rounded-lg px-3 py-2 text-xs font-semibold text-amber-950 hover:bg-amber-100 cursor-pointer"
                >
                  Dismiss
                </button>
                <span aria-live="polite" className="text-[11px] font-medium text-amber-900/80">
                  {loading ? 'Retrying the published-report feed…' : ''}
                </span>
              </div>
            </div>
          </div>
        </section>
      )}

      {/* =========================================================================
          DYNAMIC SEARCH RESULTS SECTION (Only visible when user actively searches)
          ========================================================================= */}
      {hasSearched && (
        <section
          id="search-results-section"
          aria-label="Search Results"
          className="max-w-7xl mx-auto px-4 sm:px-8 lg:px-12 w-full py-8 space-y-4"
        >
          <div className="flex items-center justify-between text-xs text-neutral-500 pb-2 border-b border-neutral-200">
            <span className="font-semibold text-neutral-800">
              {say('Verified Records')} ({filteredReports.length})
            </span>
            <button
              onClick={() => {
                qaAbortRef.current?.abort();
                setHasSearched(false);
                setSearchQuery('');
                setSelectedDomain('All Election Domains');
                setUploadedFile(null);
                setUploadedPreview(null);
                setQaResponse(null);
                setQaError(null);
                setQaQuestion(null);
                showOffline(null);
                setNewerAnswer(null);
                setQaRetry(null);
                setSearchValidation(null);
              }}
              className="text-emerald-700 hover:underline cursor-pointer font-medium"
            >
              Clear Results
            </button>
          </div>

          {/* Grounded Electoral Intelligence (POST /api/v1/qa/ask) */}
          {qaLoading && (!offlineReply || offlineReply.choice === 'no') && (
            <div role="status" aria-live="polite" className={`bg-emerald-50/80 border border-emerald-200/90 rounded-2xl p-4 text-emerald-950 flex items-center gap-3 shadow-xs ${qaStillChecking ? '' : 'animate-pulse'}`}>
              <Cpu className="w-5 h-5 text-emerald-700 animate-spin" />
              <div className="text-xs">
                <div className="font-bold text-emerald-900">
                  {qaStillChecking ? 'Still checking…' : 'Searching verified election information...'}
                </div>
                <div className="text-emerald-700 text-[11px]">
                  {qaStillChecking
                    ? say('This can take up to 30 seconds. There is no need to ask again.')
                    : say('Searching approved official sources and published human-reviewed findings.')}
                </div>
              </div>
            </div>
          )}

          {newerAnswer && <ChangeNote newer={newerAnswer} />}

          {translated && (
            <TranslatedAnswerCard
              role="status"
              aria-live="polite"
              data-testid="translated-answer"
              answer={translated}
              question={qaQuestion}
              listen={(label, lang) =>
                qaResponse?.speech?.language === translated.language && <ListenToAnswerButton speech={qaResponse.speech} label={label} lang={lang} />
              }
            />
          )}

          {qaResponse && !translated && (qaResponse.outcome === 'answered' || qaResponse.outcome === 'partially_answered') && (
            <div role="status" aria-live="polite" className="bg-white border-2 border-emerald-600/30 rounded-2xl p-5 sm:p-6 shadow-sm space-y-3.5 animate-in fade-in duration-200">
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pb-3 border-b border-neutral-100">
                <div className="flex items-center gap-2">
                  <span className="w-2.5 h-2.5 rounded-full bg-emerald-600" />
                  <span className="text-xs font-mono font-bold uppercase tracking-wider text-emerald-900">
                    {say('Grounded Electoral Intelligence')}
                  </span>
                  <span className="text-[10px] bg-emerald-100 text-emerald-800 font-semibold px-2 py-0.5 rounded-full border border-emerald-300">
                    {qaResponse.outcome === 'partially_answered' ? say('Partially Answered from Records') : say('Grounded in Official Records')}
                  </span>
                </div>
                <div className="text-[11px] font-mono text-neutral-500">
                  {say('Strict Evidence Guardrail')}
                </div>
              </div>

              {qaQuestion && (
                <p className="text-[11px] text-neutral-500">
                  Answer for: <span className="font-medium text-neutral-700">{qaQuestion}</span>
                </p>
              )}
              {/* Headline */}
              <div className="text-base sm:text-lg font-extrabold text-neutral-950 tracking-tight">
                <span lang={qaResponse.local?.language}>
                  {qaResponse.local?.headline ?? extractPlainText(qaResponse.headline)}
                </span>
              </div>
              <ListenToAnswerButton speech={qaResponse.speech} />

              {/* Statements */}
              <div className="space-y-2">
                {qaResponse.statements.map((stmt, idx) => {
                  // Map each statement's evidence ids to the numbered citation list so a
                  // reader can trace a sentence to the exact source it quotes.
                  const refs = stmt.source_ids
                    .map((id) => qaResponse.sources.findIndex((src) => src.evidence_id === id))
                    .filter((sourceIndex) => sourceIndex >= 0);
                  return (
                    <div key={idx} className="text-xs sm:text-sm text-neutral-800 leading-relaxed bg-neutral-50 p-3 rounded-xl border border-neutral-200/80 flex items-start gap-2">
                      <span className="text-emerald-700 font-bold font-mono text-xs mt-0.5">[{idx + 1}]</span>
                      <div>
                        <span>{extractPlainText(stmt.text)}</span>
                        {stmt.outdated && (
                          <span className="ml-2 inline-flex items-center rounded-full border border-amber-300 bg-amber-50 px-1.5 py-0.5 text-[10px] font-bold uppercase tracking-wider text-amber-800">
                            Outdated
                          </span>
                        )}
                        {refs.length > 0 && (
                          <span className="ml-1.5 font-mono text-[10px] text-emerald-700">
                            {refs.map((sourceIndex) => `[${sourceIndex + 1}]`).join(' ')}
                          </span>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>

              {/* The answer itself is never reworded; its election words are explained. */}
              <WordsExplained
                text={[qaResponse.headline, ...qaResponse.statements.map((stmt) => stmt.text)].map(extractPlainText).join(' ')}
              />

              {/* Cited Sources */}
              {qaResponse.sources.length > 0 && (
                <div className="space-y-2 pt-2 border-t border-neutral-100">
                  <div className="text-[11px] font-mono font-bold uppercase tracking-wider text-neutral-500 flex items-center gap-1.5">
                    <FileSearch className="w-3.5 h-3.5 text-emerald-700" />
                    {say('Primary Document Citations')} ({qaResponse.sources.length})
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                    {qaResponse.sources.map((src, idx) => (
                      <a
                        key={src.evidence_id || idx}
                        href={src.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="p-2.5 bg-neutral-50 hover:bg-emerald-50/50 border border-neutral-200 rounded-xl flex items-center justify-between text-xs transition-colors group"
                      >
                        <div className="min-w-0 pr-2">
                          <div className="font-mono text-[10px] text-emerald-700 font-bold">[{idx + 1}]</div>
                          <div className="font-bold text-neutral-900 group-hover:text-emerald-800 truncate">
                            {src.publisher || say('Official Electoral Registry')}
                          </div>
                          <div className="text-[10px] text-neutral-500 font-mono truncate">
                            {src.kind === 'official_source' ? 'Official Source' : say('Published Reviewed Report')}
                            {src.version_number ? ` · version ${src.version_number}` : ''}
                            {src.published_at ? ` · ${src.published_at}` : ''}
                          </div>
                          {src.superseded && (
                            <div className="mt-1 inline-flex items-center rounded-full border border-amber-300 bg-amber-50 px-1.5 py-0.5 text-[10px] font-bold uppercase tracking-wider text-amber-800">
                              {say('Superseded — shown for history only')}
                            </div>
                          )}
                        </div>
                        <ExternalLink className="w-3.5 h-3.5 text-neutral-500 group-hover:text-emerald-700 flex-shrink-0" />
                      </a>
                    ))}
                  </div>
                </div>
              )}

              {/* Caveats */}
              {qaResponse.caveats.length > 0 && (
                <div className="p-3 bg-amber-50/80 border border-amber-200/80 rounded-xl text-amber-950 text-xs space-y-1">
                  {qaResponse.caveats.map((c, idx) => (
                    <div key={idx} className="flex items-start gap-1.5">
                      <span className="font-bold uppercase tracking-wider text-[10px] text-amber-800">Notice:</span>
                      <span>{qaResponse.local?.caveats[idx] ?? extractPlainText(c.text)}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {qaResponse && qaResponse.outcome !== 'answered' && qaResponse.outcome !== 'partially_answered' && (
            <div className="bg-amber-50/70 border border-amber-200 rounded-2xl p-5 shadow-sm space-y-3 animate-in fade-in duration-200">
              <div className="flex items-center gap-2">
                <span className="w-2.5 h-2.5 rounded-full bg-amber-500" />
                <span className="text-xs font-mono font-bold uppercase tracking-wider text-amber-900">
                  {qaResponse.outcome === 'needs_clarification' || qaResponse.outcome === 'clarification_needed'
                    ? say('Clarification Needed')
                    : qaResponse.outcome === 'under_review'
                    ? say('Under Review')
                    : qaResponse.outcome === 'conflicting_evidence'
                    ? say('Conflicting Evidence')
                    : qaResponse.outcome === 'out_of_scope' || qaResponse.outcome === 'abstain_not_electoral'
                    ? say('Out of Electoral Scope')
                    : qaResponse.outcome === 'unavailable'
                    ? say('No Answer Right Now')
                    : say('Insufficient Official Evidence')}
                </span>
              </div>
              <p className="text-sm text-neutral-800 font-medium" lang={qaResponse.local?.language}>
                {qaResponse.local?.headline ?? extractPlainText(qaResponse.headline)}
              </p>
              {tryAgain}
              {qaResponse.clarifications && qaResponse.clarifications.length > 0 && (
                <div className="space-y-1.5 pt-2 border-t border-amber-200/60">
                  {qaResponse.clarifications.map((cl, idx) => (
                    <p key={idx} className="text-xs text-amber-900 italic">
                      • {qaResponse.local?.clarifications[idx] ?? extractPlainText(cl.prompt)}
                    </p>
                  ))}
                  {qaResponse.clarifications.some((cl) => cl.kind === 'language') && (
                    <div className="flex flex-wrap gap-2 pt-1" role="group" aria-label="Language of your question">
                      {LANGUAGES.map((code) => (
                        <button
                          key={code}
                          type="button"
                          lang={code}
                          onClick={() => void handleSearchSubmit(undefined, qaQuestion ?? undefined, { language: code })}
                          className="px-3 py-1.5 rounded-lg border border-amber-300 bg-white text-xs font-semibold text-amber-950 hover:bg-amber-100 cursor-pointer"
                        >
                          {LANGUAGE_NAMES[code]}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              )}
              {qaResponse.caveats.length > 0 && (
                <div className="space-y-1 pt-2 border-t border-amber-200/60">
                  {qaResponse.caveats.map((c, idx) => (
                    <p key={idx} className="text-xs text-amber-950">
                      <span className="font-bold text-[10px] uppercase text-amber-800">Notice: </span>
                      {qaResponse.local?.caveats[idx] ?? extractPlainText(c.text)}
                    </p>
                  ))}
                </div>
              )}
            </div>
          )}

          {qaResponse && <SaveNote question={qaQuestion} onOpenPastQuestions={onOpenPastQuestions} />}

          {qaExplained && (
            <div role="alert" aria-live="assertive" className="p-3 bg-neutral-100 border border-neutral-200 rounded-xl text-neutral-600 text-xs flex items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                <span className="w-2 h-2 rounded-full bg-amber-500" />
                <span>
                  {say(qaError!)} {say('Published-report search remains available.')}
                </span>
              </div>
              {tryAgain}
            </div>
          )}

          {offlineReply && !(offlineReply.state === 'checking' && offlineReply.choice === 'no') && (
            <OfflineAnswer
              reply={offlineReply}
              isOnline={isOnline}
              explained={qaExplained}
              onChoose={(choice) => {
                showOffline({ ...offlineReply, choice });
                if (choice === 'yes') return;
                void savedAnswers.wait(offlineReply.question).then((kept) => {
                  // The state may have changed while the question was being kept.
                  if (offlineRef.current?.question === offlineReply.question) showOffline({ ...offlineRef.current, kept });
                });
              }}
              onAsk={askPast}
              onOpenPastQuestions={onOpenPastQuestions}
            />
          )}

          {searchValidation ? (
            <div
              id="search-validation"
              role="alert"
              className="rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-xs font-medium text-amber-950"
            >
              {searchValidation}
            </div>
          ) : loading ? (
            <div className="text-center py-12 text-xs text-neutral-500">
              Searching published reports...
            </div>
          ) : filteredReports.length === 0 ? (
            <div className="text-center py-12 bg-white rounded-2xl border border-neutral-200 p-8 space-y-3">
              <FileCheck2 className="w-8 h-8 text-neutral-500 mx-auto" />
              <div className="text-sm font-bold text-neutral-900">
                {feedError
                  ? 'Published reports could not be loaded'
                  : qaError
                    ? say('No published report matches this claim')
                    : say('No verified reports matching query')}
              </div>
              <p className="text-xs text-neutral-500 max-w-sm mx-auto">
                {!SUBMISSIONS_OPEN
                  ? say('Sending claims for human review is not open yet.')
                  : qaError
                  ? say('AI answering is offline on this deployment, so this claim cannot be assessed automatically yet. You can still submit it for human review.')
                  : say('This claim has not yet been processed. Submit it to our multi-agent pipeline for immediate analysis.')}
              </p>
              {SUBMISSIONS_OPEN && (
              <button
                onClick={handleActionSubmit}
                className="mt-2 inline-flex items-center gap-1.5 px-4 py-2 bg-emerald-700 text-white rounded-xl text-xs font-semibold hover:bg-emerald-800 transition-colors cursor-pointer"
              >
                <Send className="w-3.5 h-3.5" />
                <span>{say('Submit for Verification')}</span>
              </button>
              )}
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
              {filteredReports.map((report) => {
                return (
                  <article
                    key={report.report_id}
                    className="bg-white rounded-2xl border border-neutral-200/90 hover:border-emerald-600/60 p-5 transition-all shadow-xs hover:shadow-md space-y-3 flex flex-col justify-between group"
                  >
                    <div className="space-y-3">
                      <div className="flex items-center justify-between gap-2">
                        <LabelBadge label={report.label} size="sm" />
                        <div className="flex items-center gap-1.5">
                          <span className="text-[10px] font-mono text-neutral-500">
                            v{report.version}
                          </span>
                        </div>
                      </div>

                      <h2
                        onClick={() => onSelectReport(report.report_id)}
                        className="font-bold text-sm text-neutral-950 group-hover:text-emerald-800 transition-colors leading-snug cursor-pointer"
                        tabIndex={0}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter') onSelectReport(report.report_id);
                        }}
                      >
                        "{report.claim}"
                      </h2>

                      {/* Summary with Plain-Language Mode */}
                      <div className="text-xs text-neutral-600 leading-relaxed">
                        {plainLanguage && labelMeaning(report.label) && (
                          <p className="mb-1.5 font-medium text-neutral-900">{labelMeaning(report.label)}</p>
                        )}
                        <p className={plainLanguage ? undefined : 'line-clamp-3'}>{report.summary}</p>
                      </div>
                    </div>

                    <div className="pt-3 border-t border-neutral-100 flex items-center justify-between text-[11px] text-neutral-500">
                      <button
                        type="button"
                        onClick={() => onSelectReport(report.report_id)}
                        className="text-emerald-700 hover:underline font-semibold flex items-center gap-1 cursor-pointer"
                      >
                        <span>{say('Audit Trail & Proofs')}</span>
                        <ExternalLink className="w-3 h-3" />
                      </button>
                    </div>
                  </article>
                );
              })}
            </div>
          )}
        </section>
      )}

      {/* =========================================================================
          SECTION 1: WHY US (Why infoTrust - Portrait Feature Card Showcase)
          ========================================================================= */}
      <section id="why-us" className="max-w-7xl mx-auto px-4 sm:px-8 lg:px-12 w-full py-16 sm:py-24 border-b border-neutral-200/80">
        <div className="max-w-3xl mb-12 space-y-2">
          <div className="inline-flex items-center gap-2 text-xs font-bold text-emerald-700 uppercase tracking-wider">
            <Shield className="w-4 h-4" />
            <span>Why infoTrust</span>
          </div>
          <h2 className="text-2xl sm:text-4xl font-extrabold text-neutral-950 tracking-tight">
            {say('Cryptographic Integrity in an Age of Disinformation')}
          </h2>
          <p className="text-sm text-neutral-600 leading-relaxed">
            {say('infoTrust combines automated claim extraction and evidence search, approval by an authorised human reviewer, and integrity hashes for published reports anchored on Arbitrum.')}
          </p>
        </div>

        {/* 4-Column Showcase (High-Contrast Frosted Glass Card with Brand Emerald Accents) */}
        <div className="bg-white/95 backdrop-blur-md border border-emerald-200/90 rounded-3xl sm:rounded-[36px] shadow-xl shadow-emerald-950/5 overflow-hidden mt-8">
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 divide-y md:divide-y-0 lg:divide-x divide-emerald-100">
            
            {/* Column 01: TAMPER-PROOF ANCHORING */}
            <div className="p-7 sm:p-9 flex flex-col justify-between group hover:bg-emerald-50/50 transition-all duration-300">
              <div className="space-y-4">
                <div aria-hidden="true" className="text-4xl sm:text-5xl font-extrabold text-emerald-600 tracking-tight font-mono group-hover:text-emerald-700 transition-colors select-none">
                  01
                </div>
                <h3 className="text-sm sm:text-base font-extrabold text-neutral-950 tracking-wider uppercase leading-snug group-hover:text-emerald-900 transition-colors">
                  {say('Tamper-Proof Anchoring')}
                </h3>
                <p className="text-xs sm:text-sm text-neutral-600 leading-relaxed font-normal">
                  {say('Every published fact-check is canonicalised via RFC 8785 and its hash is anchored on Arbitrum, so anyone can check offline that a published report has not been altered.')}
                </p>
              </div>
              <div className="pt-6">
                <div className="w-8 h-1 bg-emerald-600 rounded-full group-hover:w-14 group-hover:bg-emerald-500 transition-all duration-300" />
              </div>
            </div>

            {/* Column 02: MULTIMODAL FORENSICS */}
            <div className="p-7 sm:p-9 flex flex-col justify-between group hover:bg-emerald-50/50 transition-all duration-300">
              <div className="space-y-4">
                <div aria-hidden="true" className="text-4xl sm:text-5xl font-extrabold text-emerald-600 tracking-tight font-mono group-hover:text-emerald-700 transition-colors select-none">
                  02
                </div>
                <h3 className="text-sm sm:text-base font-extrabold text-neutral-950 tracking-wider uppercase leading-snug group-hover:text-emerald-900 transition-colors">
                  {say('Multimodal Claim Checks')}
                </h3>
                <p className="text-xs sm:text-sm text-neutral-600 leading-relaxed font-normal">
                  {say('Accepts text statements, links, images, PDFs, voice notes, and video, and extracts the claims they contain. It checks claims, not whether media is genuine, and abstains when evidence is missing.')}
                </p>
              </div>
              <div className="pt-6">
                <div className="w-8 h-1 bg-emerald-600 rounded-full group-hover:w-14 group-hover:bg-emerald-500 transition-all duration-300" />
              </div>
            </div>

            {/* Column 03: HUMAN EDITORIAL RIGOR */}
            <div className="p-7 sm:p-9 flex flex-col justify-between group hover:bg-emerald-50/50 transition-all duration-300">
              <div className="space-y-4">
                <div aria-hidden="true" className="text-4xl sm:text-5xl font-extrabold text-emerald-600 tracking-tight font-mono group-hover:text-emerald-700 transition-colors select-none">
                  03
                </div>
                <h3 className="text-sm sm:text-base font-extrabold text-neutral-950 tracking-wider uppercase leading-snug group-hover:text-emerald-900 transition-colors">
                  {say('Human Editorial Rigor')}
                </h3>
                <p className="text-xs sm:text-sm text-neutral-600 leading-relaxed font-normal">
                  {say('Automated checks are preliminary. An authorised InfoTrust reviewer checks the evidence and approves the finding before anything is published.')}
                </p>
              </div>
              <div className="pt-6">
                <div className="w-8 h-1 bg-emerald-600 rounded-full group-hover:w-14 group-hover:bg-emerald-500 transition-all duration-300" />
              </div>
            </div>

            {/* Column 04: NATIONWIDE REACH */}
            <div className="p-7 sm:p-9 flex flex-col justify-between group hover:bg-emerald-50/50 transition-all duration-300">
              <div className="space-y-4">
                <div aria-hidden="true" className="text-4xl sm:text-5xl font-extrabold text-emerald-600 tracking-tight font-mono group-hover:text-emerald-700 transition-colors select-none">
                  04
                </div>
                <h3 className="text-sm sm:text-base font-extrabold text-neutral-950 tracking-wider uppercase leading-snug group-hover:text-emerald-900 transition-colors">
                  {say('Nationwide Reach')}
                </h3>
                <p className="text-xs sm:text-sm text-neutral-600 leading-relaxed font-normal">
                  {say('Speak or type in English, Nigerian Pidgin, Hausa, Yorùbá or Igbo, and InfoTrust replies in that language. Translations are automatic, so the English answer is shown too.')}
                </p>
              </div>
              <div className="pt-6">
                <div className="w-8 h-1 bg-emerald-600 rounded-full group-hover:w-14 group-hover:bg-emerald-500 transition-all duration-300" />
              </div>
            </div>

          </div>
        </div>
      </section>

      {/* =========================================================================
          SECTION 2: SERVICES (Platform Capabilities - Interactive Popped Showcase)
          ========================================================================= */}
      <section id="services" className="max-w-7xl mx-auto px-4 sm:px-8 lg:px-12 w-full py-16 sm:py-20 border-b border-neutral-200/80">
        <div className="max-w-3xl mb-12 space-y-2">
          <div className="inline-flex items-center gap-2 text-xs font-bold text-emerald-700 uppercase tracking-wider">
            <Layers className="w-4 h-4" />
            <span>{say('Core Capabilities')}</span>
          </div>
          <h2 className="text-2xl sm:text-4xl font-extrabold text-neutral-950 tracking-tight">
            {say('Comprehensive Verification Services')}
          </h2>
          <p className="text-sm text-neutral-600 leading-relaxed">
            {say('Enterprise and citizen solutions built for speed, evidentiary rigor, and complete transparency.')}
          </p>
        </div>

        {/* Interactive Showcase: Unified Card Component with Smooth Spring Transitions (Cross-fading layers, no unmounts) */}
        <div className="flex flex-col lg:flex-row gap-5 lg:gap-6 lg:items-center items-stretch py-8">
          {servicesList.map((svc, idx) => {
            const isActive = activeServiceIdx === idx;
            const IconComponent = svc.icon;

            return (
              <div
                key={svc.id}
                onMouseEnter={() => setActiveServiceIdx(idx)}
                onClick={() => setActiveServiceIdx(idx)}
                className={`w-full relative rounded-3xl cursor-pointer overflow-hidden transform-gpu transition-all duration-500 ease-[cubic-bezier(0.25,1,0.5,1)] flex flex-col justify-between group ${
                  isActive
                    ? 'lg:flex-[2.2] xl:flex-[2.3] lg:h-[460px] min-h-[460px] -translate-y-2 z-20 shadow-[0_25px_60px_-15px_rgba(6,78,59,0.35)]'
                    : 'lg:flex-1 lg:h-[350px] min-h-[350px] translate-y-0 z-10 shadow-xs hover:shadow-xl'
                }`}
              >
                {/* Layer 1: Inactive White Background with Subtle Border (Fades smoothly out on active) */}
                <div
                  className={`absolute inset-0 bg-white rounded-3xl border border-neutral-200/90 transition-opacity duration-500 ease-out ${
                    isActive ? 'opacity-0 pointer-events-none' : 'opacity-100'
                  }`}
                />

                {/* Layer 2: Active Emerald Gradient Background (Fades smoothly in on active, zero popping) */}
                <div
                  className={`absolute inset-0 bg-gradient-to-br from-emerald-800 via-emerald-900 to-emerald-950 rounded-3xl border border-emerald-400/40 ring-4 ring-emerald-500/20 shadow-2xl transition-opacity duration-500 ease-out ${
                    isActive ? 'opacity-100' : 'opacity-0 pointer-events-none'
                  }`}
                >
                  {/* Ambient Glow & Watermark Icon */}
                  <div className="absolute -inset-1 bg-gradient-to-tr from-emerald-600/30 via-teal-500/20 to-emerald-400/10 rounded-3xl blur-2xl pointer-events-none animate-pulse" />
                  <div className="absolute -right-10 -bottom-10 w-60 h-60 bg-emerald-500/15 rounded-full blur-3xl pointer-events-none transition-transform duration-500 group-hover:scale-125" />
                  <div className="absolute right-5 top-5 opacity-10 text-white pointer-events-none transition-transform duration-500 group-hover:scale-110 group-hover:rotate-6">
                    <IconComponent className="w-32 h-32" />
                  </div>
                </div>

                {/* Card Content (Always mounted, smoothly transitions colors, typography, and controls) */}
                <div className="relative z-10 flex-1 flex flex-col justify-between p-6 sm:p-7">
                  {/* Keyboard path for selecting a card without nesting controls. */}
                  <button
                    type="button"
                    onClick={() => setActiveServiceIdx(idx)}
                    className="sr-only focus:not-sr-only focus:absolute focus:top-2 focus:left-2 focus:z-30 focus:rounded focus:bg-white focus:px-2 focus:py-1 focus:text-xs focus:font-semibold focus:text-emerald-900"
                  >
                    Show details for {say(svc.title)}
                  </button>
                  {/* Top Row: Circular Icon Badge & Step / Tag */}
                  <div>
                    <div className="flex items-center justify-between gap-3">
                      <div className="flex items-center gap-2.5">
                        {/* Perfect Circle Icon Badge */}
                        <div
                          className={`rounded-full flex items-center justify-center font-black flex-shrink-0 transition-all duration-500 ease-out ${
                            isActive
                              ? 'w-12 h-12 bg-white text-emerald-950 shadow-xl scale-105'
                              : 'w-9 h-9 bg-neutral-100 text-neutral-700 shadow-xs'
                          }`}
                        >
                          <IconComponent
                            className={`transition-all duration-500 ${
                              isActive ? 'w-6 h-6 text-emerald-900' : 'w-4 h-4 text-neutral-700'
                            }`}
                          />
                        </div>
                        <span
                          className={`text-xs font-mono font-bold tracking-wider transition-colors duration-500 ${
                            isActive ? 'text-emerald-300' : 'text-neutral-500 group-hover:text-emerald-700'
                          }`}
                        >
                          {svc.num} {isActive ? '/ SELECTED' : ''}
                        </span>
                      </div>

                      {/* Tag Pill */}
                      <span
                        className={`text-[10px] font-mono uppercase tracking-wider font-bold px-2.5 py-0.5 rounded-full shadow-xs transition-all duration-500 ${
                          isActive
                            ? 'opacity-100 translate-x-0 bg-emerald-800/80 border border-emerald-500/40 text-emerald-200'
                            : 'opacity-0 translate-x-2 pointer-events-none'
                        }`}
                      >
                        {say(svc.tag)}
                      </span>
                    </div>

                    {/* Title, Subtitle & Description with smooth typographic morph */}
                    <div className="mt-5 transition-all duration-500">
                      <h3
                        className={`font-extrabold tracking-tight leading-tight text-xl sm:text-2xl transition-colors duration-500 ${
                          isActive
                            ? 'text-white'
                            : 'text-neutral-900 group-hover:text-emerald-950'
                        }`}
                      >
                        {say(svc.title)}
                      </h3>
                      <p
                        className={`text-xs sm:text-sm font-semibold mt-1 transition-colors duration-500 ${
                          isActive ? 'text-emerald-200' : 'text-neutral-500 line-clamp-1'
                        }`}
                      >
                        {say(svc.subtitle)}
                      </p>
                      <p
                        className={`text-xs sm:text-sm leading-relaxed mt-2.5 transition-colors duration-500 line-clamp-3 ${
                          isActive
                            ? 'text-emerald-100/90'
                            : 'text-neutral-600'
                        }`}
                      >
                        {say(svc.description)}
                      </p>
                    </div>
                  </div>

                  {/* Bottom Row: Cross-fading Active Metric/CTA vs Inactive Explore */}
                  <div
                    className="mt-6 pt-4 border-t transition-colors duration-500 relative min-h-[54px] flex items-center"
                    style={{
                      borderColor: isActive ? 'rgba(4, 120, 87, 0.4)' : 'rgba(243, 244, 246, 1)',
                    }}
                  >
                    {/* Active Bottom Content: Stat + Action Button */}
                    <div
                      className={`w-full flex items-center justify-between gap-4 transition-all duration-500 ${
                        isActive
                          ? 'opacity-100 translate-y-0 pointer-events-auto'
                          : 'opacity-0 translate-y-2 pointer-events-none absolute inset-x-0 bottom-0'
                      }`}
                    >
                      <div>
                        <div className="text-xl sm:text-2xl font-black font-mono text-white tracking-tight">
                          {say(svc.stat)}
                        </div>
                        <div className="text-[10px] font-mono text-emerald-300 uppercase tracking-wider">
                          {say(svc.statLabel)}
                        </div>
                      </div>
                      {(SUBMISSIONS_OPEN || (svc.actionType !== 'media' && svc.actionType !== 'audio')) && (
                      <button
                        onClick={(e) => {
                          e.stopPropagation();
                          setVerificationType(svc.actionType);
                          const inputEl = document.getElementById('search-input');
                          if (inputEl) {
                            inputEl.focus();
                            inputEl.scrollIntoView({ behavior: 'smooth', block: 'center' });
                          }
                        }}
                        className="px-4 sm:px-5 py-2.5 rounded-full bg-white hover:bg-neutral-100 text-emerald-950 font-bold text-xs uppercase tracking-wider transition-all duration-300 shadow-xl flex items-center gap-1.5 cursor-pointer transform hover:scale-105 active:scale-95 group/btn"
                      >
                        <span>{say(svc.actionLabel)}</span>
                        <ArrowRight className="w-3.5 h-3.5 text-emerald-900 transform group-hover/btn:translate-x-1 transition-transform duration-300" />
                      </button>
                      )}
                    </div>

                    {/* Inactive Bottom Content: Compact Stat + Explore Link */}
                    <div
                      className={`w-full flex items-center justify-between text-xs transition-all duration-500 ${
                        !isActive
                          ? 'opacity-100 translate-y-0 pointer-events-auto'
                          : 'opacity-0 -translate-y-2 pointer-events-none absolute inset-x-0 bottom-0'
                      }`}
                    >
                      <span className="font-mono text-neutral-500 text-[11px] font-semibold">
                        {say(svc.stat)}
                      </span>
                      <span className="font-bold text-emerald-700 flex items-center gap-1 group-hover:translate-x-1.5 transition-transform duration-300">
                        <span>Explore</span>
                        <ArrowRight className="w-3.5 h-3.5" />
                      </span>
                    </div>
                  </div>
                </div>
              </div>
            );
          })}
        </div>

        {/* Bottom Pagination & Progress Line (Matching Reference Design) */}
        <div className="flex flex-col sm:flex-row items-center justify-between gap-6 pt-8 mt-8 border-t border-neutral-200/70">
          <div className="text-xs text-neutral-500 flex items-center gap-2">
            <span className="w-2 h-2 rounded-full bg-emerald-600 animate-pulse" />
            <span>{say('Select any card or number to inspect service capabilities')}</span>
          </div>

          <div className="flex items-center gap-6 sm:gap-8">
            {/* Prev / Next Arrows */}
            <div className="flex items-center gap-1.5">
              <button
                onClick={() => setActiveServiceIdx((prev) => (prev > 0 ? prev - 1 : servicesList.length - 1))}
                className="p-2 rounded-full border border-neutral-200 hover:bg-neutral-100 text-neutral-600 hover:text-neutral-950 transition-colors cursor-pointer"
                title="Previous Service"
                aria-label="Previous service"
              >
                <ChevronLeft className="w-4 h-4" />
              </button>
              <button
                onClick={() => setActiveServiceIdx((prev) => (prev < servicesList.length - 1 ? prev + 1 : 0))}
                className="p-2 rounded-full border border-neutral-200 hover:bg-neutral-100 text-neutral-600 hover:text-neutral-950 transition-colors cursor-pointer"
                title="Next Service"
                aria-label="Next service"
              >
                <ChevronRight className="w-4 h-4" />
              </button>
            </div>

            {/* Progress Bar (Matching Reference Red Line in Emerald) */}
            <div className="w-28 sm:w-44 h-1 bg-neutral-200 rounded-full overflow-hidden">
              <div
                className="h-full bg-emerald-600 transition-all duration-500 ease-out"
                style={{ width: `${((activeServiceIdx + 1) / servicesList.length) * 100}%` }}
              />
            </div>

            {/* Number Indicators: 1  2  3  4 (Matching Reference Typography) */}
            <div className="flex items-baseline gap-4 sm:gap-6 font-mono select-none">
              {servicesList.map((svc, idx) => (
                <button
                  key={svc.id}
                  onClick={() => setActiveServiceIdx(idx)}
                  className={`transition-all duration-300 cursor-pointer ${
                    activeServiceIdx === idx
                      ? 'text-3xl sm:text-4xl font-extrabold text-neutral-950 scale-110'
                      : 'text-sm sm:text-base font-bold text-neutral-300 hover:text-neutral-600'
                  }`}
                  aria-label={`Select service ${idx + 1}: ${say(svc.title)}`}
                  aria-current={activeServiceIdx === idx ? 'true' : undefined}
                >
                  {idx + 1}
                </button>
              ))}
            </div>
          </div>
        </div>
      </section>

      {/* =========================================================================
          SECTION 3: HOW IT WORKS (The 5-Stage Verification Pipeline with Scroll Reveal)
          ========================================================================= */}
      <section
        ref={pipelineRef}
        id="how-it-works"
        className="max-w-7xl mx-auto px-4 sm:px-8 lg:px-12 w-full py-20 sm:py-28 border-b border-neutral-200/80 bg-neutral-50/40 relative overflow-hidden"
      >
        {/* Section Header */}
        <div className="max-w-3xl mb-16 space-y-3">
          <div className="inline-flex items-center gap-2 text-xs font-bold text-emerald-700 uppercase tracking-wider bg-emerald-50 border border-emerald-200/60 px-3 py-1 rounded-full">
            <Activity className="w-4 h-4 text-emerald-600" />
            <span>{say('Verification Pipeline')}</span>
          </div>
          <h2 className="text-2xl sm:text-4xl lg:text-5xl font-extrabold text-neutral-950 tracking-tight leading-tight">
            {say('How infoTrust Verifies Information')}
          </h2>
          <p className="text-sm sm:text-base text-neutral-600 leading-relaxed max-w-2xl">
            {say('A multi-stage process in which automated checks are preliminary and an authorised reviewer approves every finding before it is published.')}
          </p>
          <p hidden={plainLanguage} className="inline-flex items-center gap-2 text-xs font-bold text-amber-900 bg-amber-50 border border-amber-300 px-3 py-1 rounded-full">
            <AlertTriangle className="w-3.5 h-3.5 text-amber-700" aria-hidden="true" />
            <span>Illustrative example — not a real verification result. Sample data only.</span>
          </p>
        </div>

        {/* =========================================================================
            DESKTOP & TABLET: ALTERNATING ANIMATED STACK WITH CONNECTING SPINE
            ========================================================================= */}
        <div className="relative hidden lg:block my-6 py-4">
          {/* Continuous Central Connecting Spine Line (Hairline thin, reduced opacity) */}
          <div className="absolute left-1/2 -translate-x-1/2 top-8 bottom-12 w-[1.5px] bg-neutral-200/50 rounded-full z-0" />

          {/* Dynamic Active Progress Fill Line (Hairline thin, refined subtle emerald glow) */}
          <div
            className="absolute left-1/2 -translate-x-1/2 top-8 w-[1.5px] bg-gradient-to-b from-emerald-500/40 via-teal-400/40 to-emerald-500/30 rounded-full transition-all duration-700 ease-out z-0"
            style={{
              height: pipelineRevealed
                ? `${Math.max(((activePipelineStep + 1) / pipelineSteps.length) * 100, 15)}%`
                : '0%',
            }}
          />

          {/* Animated Laser Light Beam Traveling Continuously Down the Spine (Hairline light packet) */}
          <div className="absolute left-1/2 -translate-x-1/2 top-8 bottom-12 w-[1.5px] overflow-hidden pointer-events-none z-0">
            <div className="w-full h-32 bg-gradient-to-b from-transparent via-emerald-400/70 to-transparent rounded-full animate-beam" />
          </div>

          {/* The 5 Alternating Stack Rows */}
          <div className="space-y-12 lg:space-y-16 relative z-10">
            {pipelineSteps.map((step, idx) => {
              const IconComp = step.icon;
              const isLeft = idx % 2 === 0;
              const isPassed = idx <= activePipelineStep;
              const isCurrent = idx === activePipelineStep;

              return (
                <div
                  key={step.num}
                  onMouseEnter={() => setActivePipelineStep(idx)}
                  onClick={() => setActivePipelineStep(idx)}
                  className="relative flex items-center w-full z-10 cursor-pointer"
                  style={{ zIndex: isCurrent ? 50 : 20 + idx }}
                >
                  {/* Central Milestone Node on the Spine (Sleek, white background, refined ring) */}
                  <div className="absolute left-1/2 -translate-x-1/2 top-1/2 -translate-y-1/2 z-30">
                    <div
                      className={`w-11 h-11 rounded-full border transition-all duration-500 flex items-center justify-center bg-white shadow-xs relative ${
                        isCurrent
                          ? 'border-emerald-500 text-emerald-800 ring-4 ring-emerald-400/20 shadow-md scale-105'
                          : isPassed
                          ? 'border-neutral-300 text-neutral-700 bg-neutral-50'
                          : 'border-neutral-200 text-neutral-500 bg-white hover:border-emerald-300 hover:text-emerald-700'
                      }`}
                    >
                      <IconComp className="w-4 h-4" />
                      {isCurrent && (
                        <span className="absolute -inset-1 rounded-full bg-emerald-400/20 animate-ping pointer-events-none" />
                      )}
                    </div>
                  </div>

                  {/* Horizontal Connector Rail (Hairline thin, reduced opacity, smooth transition) */}
                  {isLeft ? (
                    <div
                      className={`absolute right-1/2 top-1/2 -translate-y-1/2 h-[1.5px] w-[calc(4%_+_1.5rem)] transition-all duration-500 z-10 ${
                        isCurrent
                          ? 'bg-gradient-to-l from-emerald-400/60 via-teal-400/40 to-emerald-500/30 animate-connector'
                          : isPassed
                          ? 'bg-neutral-300/60'
                          : 'bg-neutral-200/40'
                      }`}
                    />
                  ) : (
                    <div
                      className={`absolute left-1/2 top-1/2 -translate-y-1/2 h-[1.5px] w-[calc(4%_+_1.5rem)] transition-all duration-500 z-10 ${
                        isCurrent
                          ? 'bg-gradient-to-r from-emerald-400/60 via-teal-400/40 to-emerald-500/30 animate-connector'
                          : isPassed
                          ? 'bg-neutral-300/60'
                          : 'bg-neutral-200/40'
                      }`}
                    />
                  )}

                  {/* Card Container (Alternating Left / Right) */}
                  <div
                    className={`w-full lg:w-[47%] xl:w-[46%] ${
                      isLeft ? 'mr-auto' : 'ml-auto'
                    } transition-all duration-700 ease-[cubic-bezier(0.16,1,0.3,1)] transform-gpu ${
                      pipelineRevealed
                        ? 'opacity-100 translate-x-0'
                        : isLeft
                        ? 'opacity-0 -translate-x-16'
                        : 'opacity-0 translate-x-16'
                    }`}
                    style={{
                      transitionDelay: pipelineRevealed ? `${idx * 150}ms` : '0ms',
                    }}
                  >
                    {/* Gradient Border Wrapper (Crisp gradient border, pure white background, no green BG on hover) */}
                    <div
                      className={`p-[1.5px] rounded-3xl transition-all duration-500 ease-[cubic-bezier(0.16,1,0.3,1)] group ${
                        isCurrent
                          ? 'bg-gradient-to-br from-emerald-500/45 via-teal-400/30 to-emerald-400/20 shadow-[0_20px_50px_-15px_rgba(16,185,129,0.14)] -translate-y-2 scale-[1.015]'
                          : 'bg-gradient-to-br from-neutral-200/80 via-neutral-100 to-emerald-500/10 shadow-xs hover:shadow-xl hover:bg-gradient-to-br hover:from-emerald-500/35 hover:via-teal-400/25 hover:to-neutral-200 hover:-translate-y-1 hover:scale-[1.01]'
                      }`}
                    >
                      <div className="bg-white rounded-[22.5px] p-6 sm:p-7 relative overflow-hidden flex flex-col justify-between h-full">
                        {/* Header Row: Stage Pill & Tech Tag */}
                        <div className="flex items-center justify-between gap-3 mb-3 relative z-10">
                          <div className="flex items-center gap-2">
                            <span className="w-7 h-7 rounded-full bg-neutral-100 text-neutral-800 font-mono font-bold text-xs flex items-center justify-center border border-neutral-200/80">
                              {step.num}
                            </span>
                            <span className="font-mono text-xs font-bold text-neutral-700 uppercase tracking-wider">
                              {say(step.phase)}
                            </span>
                          </div>
                          <span className="text-[11px] font-mono uppercase px-2.5 py-0.5 rounded-full bg-neutral-100 text-neutral-700 font-bold border border-neutral-200/80 group-hover:bg-emerald-50 group-hover:text-emerald-800 group-hover:border-emerald-200 transition-colors">
                            {say(step.tag)}
                          </span>
                        </div>

                        {/* Title, Subtitle & Description */}
                        <div className="relative z-10">
                          <h3 className="text-xl sm:text-2xl font-black text-neutral-950 tracking-tight leading-snug">
                            {say(step.title)}
                          </h3>
                          <p className="text-xs sm:text-sm font-semibold text-neutral-500 mt-0.5">
                            {say(step.subtitle)}
                          </p>
                          <p className="text-xs text-neutral-600 leading-relaxed mt-2">
                            {say(step.description)}
                          </p>
                        </div>

                        {/* =========================================================================
                            ACTUAL UI INTERACTIVE DEMOS FOR EACH VERIFICATION STEP
                            ========================================================================= */}
                        <div className="relative z-10 mt-4" hidden={plainLanguage}>
                          {/* Step 1: Actual Ingestion Console UI Demo */}
                          {idx === 0 && (
                            <div className="rounded-2xl bg-neutral-50/90 border border-neutral-200/80 p-3.5 space-y-2.5 font-sans">
                              {/* Channel Switcher */}
                              <div className="flex items-center justify-between">
                                <div className="flex items-center gap-1 p-0.5 bg-white rounded-lg border border-neutral-200 text-[10px] font-semibold text-neutral-600">
                                  <span className="px-2 py-0.5 rounded bg-emerald-700 text-white font-bold flex items-center gap-1 shadow-xs">
                                    <Globe className="w-2.5 h-2.5" />
                                    <span>Web</span>
                                  </span>
                                  <span className="px-2 py-0.5 rounded hover:text-neutral-900 flex items-center gap-1 text-neutral-500">
                                    <Terminal className="w-2.5 h-2.5" />
                                    <span>API</span>
                                  </span>
                                </div>
                                <span className="text-[9px] font-mono px-2 py-0.5 rounded-full bg-amber-50 text-amber-900 border border-amber-300 font-bold flex items-center gap-1">
                                  ILLUSTRATIVE
                                </span>
                              </div>

                              {/* Incoming Statement Payload */}
                              <div className="p-2.5 bg-white rounded-xl border border-neutral-200 text-xs text-neutral-800 font-medium leading-relaxed">
                                <span className="text-neutral-500 block text-[9.5px] font-mono mb-0.5">SAMPLE SUBMISSION:</span>
                                &ldquo;INEC says the 2027 presidential election will hold on [sample date]. Honestly, nobody will even turn up.&rdquo;
                                
                                {/* Audio Attachment Pill */}
                                <div className="mt-2 flex items-center gap-2 px-2.5 py-1 rounded-lg bg-neutral-100/80 border border-neutral-200/80 text-[10.5px] font-mono text-neutral-700">
                                  <Mic className="w-3 h-3 text-emerald-700" />
                                  <span className="font-semibold">sample_voice_note.ogg</span>
                                  <span className="text-neutral-500">· sample</span>
                                  <span className="text-emerald-700 font-bold ml-auto tracking-tighter">▂▃▅▇▅▃▂</span>
                                </div>
                              </div>

                              {/* Upload handling (illustrative) */}
                              <div className="p-2 rounded-xl bg-neutral-100/90 border border-neutral-200/90 font-mono text-[9.5px] space-y-1">
                                <div className="flex items-center justify-between text-neutral-500 font-semibold">
                                  <span>UPLOAD CHECKS</span>
                                  <span className="text-neutral-700 font-bold">STATUS: STORED PRIVATELY</span>
                                </div>
                                <div className="text-neutral-700 truncate bg-white px-2 py-1 rounded border border-neutral-200/80 font-mono">
                                  Type, size and length checked · sample, not a real upload
                                </div>
                              </div>
                            </div>
                          )}

                          {/* Step 2: Actual Atomic Claim Extraction & Disaggregation UI Demo */}
                          {idx === 1 && (
                            <div className="rounded-2xl bg-neutral-50/90 border border-neutral-200/80 p-3.5 space-y-2.5 font-sans">
                              {/* Triage Banner */}
                              <div className="flex items-center justify-between text-[10.5px]">
                                <span className="font-mono text-[10px] text-neutral-500 font-semibold uppercase">
                                  Atomic Claim Triage
                                </span>
                                <span className="px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-800 border border-emerald-200 font-bold font-mono text-[9.5px] flex items-center gap-1">
                                  <ShieldCheck className="w-3 h-3 text-emerald-600" />
                                  SAFE ABSTENTION: ON
                                </span>
                              </div>

                              {/* Dissected Claim Cards */}
                              <div className="space-y-1.5">
                                {/* Claim 1: Factual Assertion */}
                                <div className="p-2 bg-white rounded-xl border border-neutral-200 flex items-start justify-between gap-2.5">
                                  <div className="text-xs">
                                    <div className="flex items-center gap-1.5 mb-0.5">
                                      <span className="px-1.5 py-0.2 rounded bg-emerald-100 text-emerald-900 font-mono font-bold text-[9px] uppercase">
                                        Factual Assertion
                                      </span>
                                      <span className="text-[9.5px] font-mono text-neutral-600 font-semibold">Attributed to INEC</span>
                                    </div>
                                    <p className="text-neutral-800 font-medium text-[11.5px]">
                                      &ldquo;The 2027 presidential election will hold on [sample date].&rdquo;
                                    </p>
                                  </div>
                                  <span className="px-1.5 py-0.5 rounded bg-neutral-100 text-[9.5px] font-mono font-semibold text-neutral-600 whitespace-nowrap">
                                    Queued
                                  </span>
                                </div>

                                {/* Claim 2: Rhetoric Filtered */}
                                <div className="p-2 bg-white rounded-xl border border-neutral-200 flex items-start justify-between gap-2.5 opacity-75">
                                  <div className="text-xs">
                                    <div className="flex items-center gap-1.5 mb-0.5">
                                      <span className="px-1.5 py-0.2 rounded bg-neutral-100 text-neutral-600 font-mono font-bold text-[9px] uppercase">
                                        Not Fact-Checkable
                                      </span>
                                      <span className="text-[9.5px] font-mono text-neutral-500">Prediction / opinion</span>
                                    </div>
                                    <p className="text-neutral-500 line-through text-[11.5px]">
                                      &ldquo;Honestly, nobody will even turn up.&rdquo;
                                    </p>
                                  </div>
                                  <span className="px-1.5 py-0.5 rounded bg-amber-50 text-amber-800 border border-amber-200 text-[9.5px] font-mono font-semibold whitespace-nowrap">
                                    Not checked
                                  </span>
                                </div>
                              </div>

                              {/* Guardrail Metrics */}
                              <div className="flex items-center justify-between text-[9.5px] font-mono text-neutral-500 pt-0.5">
                                <span>Illustrative stage output</span>
                                <span className="text-emerald-700 font-bold">Quotes must match the source</span>
                              </div>
                            </div>
                          )}

                          {/* Step 3: Actual Evidentiary Retrieval & Citations UI Demo */}
                          {idx === 2 && (
                            <div className="rounded-2xl bg-neutral-50/90 border border-neutral-200/80 p-3.5 space-y-2.5 font-sans">
                              {/* Search Query Bar */}
                              <div className="flex items-center gap-2 px-2.5 py-1.5 rounded-xl bg-white border border-neutral-200 text-xs">
                                <Search className="w-3 h-3 text-neutral-500 flex-shrink-0" />
                                <span className="font-mono text-neutral-700 truncate text-[11px]">
                                  Query: &ldquo;INEC timetable 2027 presidential election date&rdquo;
                                </span>
                                <span className="ml-auto text-[9.5px] font-mono text-amber-800 font-bold whitespace-nowrap">
                                  Sample
                                </span>
                              </div>

                              {/* Retrieved Primary Sources */}
                              <div className="space-y-1.5">
                                {/* Source 1 */}
                                <div className="p-2 bg-white rounded-xl border border-neutral-200 text-xs space-y-1">
                                  <div className="flex items-center justify-between">
                                    <span className="font-bold text-neutral-900 flex items-center gap-1.5 text-[11.5px]">
                                      <FileCheck2 className="w-3.5 h-3.5 text-emerald-700" />
                                      INEC election timetable (sample source)
                                    </span>
                                    <span className="text-[9px] font-mono bg-emerald-50 text-emerald-800 px-1.5 py-0.2 rounded font-bold border border-emerald-200">
                                      APPROVED SOURCE
                                    </span>
                                  </div>
                                  <p className="text-[10.5px] text-neutral-600 line-clamp-1 italic bg-neutral-50 p-1 rounded border border-neutral-100">
                                    Sample quote: the passage in the timetable that states the presidential election date.
                                  </p>
                                </div>

                                {/* Source 2 */}
                                <div className="p-2 bg-white rounded-xl border border-neutral-200 text-xs space-y-1">
                                  <div className="flex items-center justify-between">
                                    <span className="font-bold text-neutral-900 flex items-center gap-1.5 text-[11.5px]">
                                      <FileSearch className="w-3.5 h-3.5 text-emerald-700" />
                                      INEC press release (sample source)
                                    </span>
                                    <span className="text-[9px] font-mono bg-neutral-100 text-neutral-700 px-1.5 py-0.2 rounded font-semibold">
                                      CONTEXT
                                    </span>
                                  </div>
                                  <p className="text-[10.5px] text-neutral-600 line-clamp-1 italic bg-neutral-50 p-1 rounded border border-neutral-100">
                                    Sample quote: a later notice that could update or confirm the timetable.
                                  </p>
                                </div>
                              </div>

                              {/* Retrieval Integrity Seal */}
                              <div className="flex items-center justify-between text-[9.5px] font-mono text-neutral-500 pt-0.5">
                                <span>Quotes must appear in the source text</span>
                                <span className="text-amber-800 font-bold">Illustrative</span>
                              </div>
                            </div>
                          )}

                          {/* Step 4: Actual Editorial Audit Console UI Demo */}
                          {idx === 3 && (
                            <div className="rounded-2xl bg-neutral-50/90 border border-neutral-200/80 p-3.5 space-y-2.5 font-sans">
                              {/* Preliminary check vs reviewer decision (illustrative) */}
                              <div className="grid grid-cols-2 gap-2 text-xs">
                                <div className="p-2 bg-white rounded-xl border border-neutral-200 space-y-1">
                                  <div className="flex items-center justify-between">
                                    <span className="text-[9.5px] font-mono font-bold text-neutral-500">AUTOMATED CHECK</span>
                                    <span className="text-[9.5px] font-mono font-bold text-amber-800">PRELIMINARY</span>
                                  </div>
                                  <p className="text-[10.5px] text-neutral-600 line-clamp-2">
                                    Compares the claimed date with the quoted timetable passage.
                                  </p>
                                </div>

                                <div className="p-2 bg-white rounded-xl border border-neutral-200 space-y-1">
                                  <div className="flex items-center justify-between">
                                    <span className="text-[9.5px] font-mono font-bold text-neutral-500">REVIEWER</span>
                                    <span className="text-[9.5px] font-mono font-bold text-neutral-700">APPROVAL NEEDED</span>
                                  </div>
                                  <p className="text-[10.5px] text-neutral-600 line-clamp-2">
                                    An authorised InfoTrust reviewer reads the evidence and approves or changes the finding.
                                  </p>
                                </div>
                              </div>

                              {/* Review checklist */}
                              <div className="p-2 bg-white rounded-xl border border-neutral-200 text-[9.5px] font-mono space-y-1 text-neutral-600">
                                <div className="flex items-center gap-1.5 text-neutral-700 font-semibold">
                                  <CheckCircle2 className="w-3 h-3 text-neutral-500" />
                                  <span>Did INEC say this? Checked separately from whether it is accurate</span>
                                </div>
                                <div className="flex items-center gap-1.5 text-neutral-700 font-semibold">
                                  <CheckCircle2 className="w-3 h-3 text-neutral-500" />
                                  <span>Nothing is published without reviewer approval</span>
                                </div>
                              </div>

                              {/* Outcome placeholder: no fabricated verdict */}
                              <div className="flex items-center justify-between p-2 rounded-xl bg-amber-50 border border-amber-300 text-xs font-mono">
                                <span className="text-amber-950 font-bold flex items-center gap-1.5 text-[11px]">
                                  <ShieldCheck className="w-3.5 h-3.5 text-amber-700" />
                                  Illustrative outcome
                                </span>
                                <span className="text-[9.5px] text-amber-900 font-semibold">
                                  Not a real verification result
                                </span>
                              </div>
                            </div>
                          )}

                          {/* Step 5: Actual On-Chain Merkle Proof Explorer UI Demo */}
                          {idx === 4 && (
                            <div className="rounded-2xl bg-neutral-50/90 border border-neutral-200/80 p-3.5 space-y-2.5 font-sans">
                              {/* Network & Block Pill */}
                              <div className="flex items-center justify-between text-xs font-mono">
                                <span className="flex items-center gap-1.5 font-bold text-neutral-900 text-[11.5px]">
                                  <Lock className="w-3 h-3 text-emerald-700" />
                                  Arbitrum L2
                                </span>
                                <span className="text-[9.5px] bg-neutral-200/80 px-2 py-0.5 rounded text-neutral-700 font-semibold">
                                  SEPOLIA 421614 · ONE 42161
                                </span>
                              </div>

                              {/* Report hash (sample) */}
                              <div className="p-2 bg-white rounded-xl border border-neutral-200 text-[9.5px] font-mono space-y-1">
                                <div className="flex items-center justify-between text-neutral-500 font-semibold">
                                  <span>REPORT HASH</span>
                                  <span className="text-amber-800 font-bold">SAMPLE</span>
                                </div>
                                <div className="text-neutral-800 bg-neutral-50 p-1.5 rounded border border-neutral-200/80 truncate font-mono font-semibold">
                                  0x… (sample hash, not a real anchor)
                                </div>
                                <div className="flex items-center justify-between text-neutral-500 pt-0.5">
                                  <span>Only after reviewer approval</span>
                                  <span>Network shown on each proof</span>
                                </div>
                              </div>

                              {/* Canonical RFC 8785 JSON Snippet (sample) */}
                              <div className="p-2 bg-neutral-900 text-neutral-200 rounded-xl font-mono text-[9px] leading-relaxed border border-neutral-800">
                                <span className="text-emerald-400 font-semibold">{`{"sample":true,"finding":"<set by reviewer>","citations":["<approved source>"],"hash":"<sample>"}`}</span>
                              </div>

                              {/* Verification Action */}
                              <div className="flex items-center justify-between text-[9.5px] font-mono text-neutral-600 pt-0.5">
                                <span className="text-neutral-700 font-semibold flex items-center gap-1">
                                  <CheckCircle2 className="w-3 h-3 text-neutral-500" />
                                  Hash can be recomputed offline
                                </span>
                                <span className="text-amber-800 font-semibold">Illustrative</span>
                              </div>
                            </div>
                          )}
                        </div>

                        {/* Card Footer */}
                        <div className="mt-4 pt-3 border-t border-neutral-100 flex items-center justify-between text-xs font-mono text-neutral-500 relative z-10">
                          <span>{say('STAGE')} {idx + 1} OF 5</span>
                          {isCurrent ? (
                            <span className="text-emerald-700 font-bold flex items-center gap-1.5">
                              <span className="w-1.5 h-1.5 rounded-full bg-emerald-600 animate-pulse" />
                              {say('Active Step Demo')}
                            </span>
                          ) : (
                            <span className="text-neutral-500 group-hover:text-emerald-700 transition-colors flex items-center gap-1">
                              <span>{say('Inspect Step')}</span>
                              <ArrowRight className="w-3.5 h-3.5 group-hover:translate-x-1 transition-transform" />
                            </span>
                          )}
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        {/* ===================== MOBILE / TABLET VERTICAL TIMELINE ===================== */}
        <div className="relative lg:hidden">
          {/* Vertical Spine Line (Hairline thin, reduced opacity) */}
          <div className="absolute left-6 top-6 bottom-6 w-[1.5px] bg-neutral-200/50 rounded-full" />
          <div
            className="absolute left-6 top-6 w-[1.5px] bg-gradient-to-b from-emerald-500/40 via-teal-400/40 to-emerald-500/30 rounded-full transition-all duration-1000 ease-out"
            style={{
              height: pipelineRevealed
                ? `${Math.max(((activePipelineStep + 1) / pipelineSteps.length) * 100, 20)}%`
                : '0%',
            }}
          />

          <div className="space-y-6 relative z-10 pl-16">
            {pipelineSteps.map((step, idx) => {
              const IconComp = step.icon;
              const isPassed = idx <= activePipelineStep;
              const isCurrent = idx === activePipelineStep;

              return (
                <div
                  key={step.num}
                  onClick={() => setActivePipelineStep(idx)}
                  className={`relative transition-all duration-700 ease-out cursor-pointer ${
                    pipelineRevealed
                      ? 'opacity-100 translate-x-0'
                      : 'opacity-0 translate-x-8'
                  }`}
                  style={{
                    transitionDelay: pipelineRevealed ? `${idx * 120}ms` : '0ms',
                  }}
                >
                  {/* Milestone Node on Vertical Spine (Hairline circle) */}
                  <div
                    className={`absolute -left-16 top-5 w-10 h-10 rounded-full border transition-all duration-500 flex items-center justify-center shadow-xs bg-white ${
                      isCurrent
                        ? 'border-emerald-500 text-emerald-800 ring-2 ring-emerald-400/30 scale-105'
                        : isPassed
                        ? 'border-neutral-300 text-neutral-700 bg-neutral-50'
                        : 'border-neutral-200 text-neutral-500 bg-white'
                    }`}
                  >
                    <IconComp className="w-4 h-4" />
                  </div>

                  {/* Gradient Border Card Wrapper */}
                  <div
                    className={`p-[1.5px] rounded-2xl transition-all duration-300 ${
                      isCurrent
                        ? 'bg-gradient-to-br from-emerald-500/45 via-teal-400/30 to-emerald-400/20 shadow-lg'
                        : 'bg-gradient-to-br from-neutral-200/80 via-neutral-100 to-emerald-500/10 shadow-xs'
                    }`}
                  >
                    <div className="bg-white rounded-[14.5px] p-5">
                      <div className="flex items-center justify-between mb-2">
                        <span className="text-xs font-mono font-bold text-neutral-800">
                          {step.num} / {say(step.phase)}
                        </span>
                        <span className="text-[10px] font-mono uppercase px-2 py-0.5 rounded-full bg-neutral-100 text-neutral-600 font-semibold border border-neutral-200/60">
                          {say(step.tag)}
                        </span>
                      </div>
                      <h4 className="font-extrabold text-base text-neutral-900">
                        {say(step.title)}
                      </h4>
                      <p className="text-xs font-semibold text-neutral-500 mt-0.5">
                        {say(step.subtitle)}
                      </p>
                      <p className="text-xs text-neutral-600 leading-relaxed mt-2">
                        {say(step.description)}
                      </p>

                      {/* Brief Demo Preview for Mobile */}
                      <div hidden={plainLanguage} className="mt-3 p-2.5 rounded-xl bg-neutral-50 border border-neutral-200/80 font-mono text-[10px] text-neutral-600 space-y-1">
                        {idx === 0 && (
                          <div className="flex items-center justify-between">
                            <span>SAMPLE CLAIM:</span>
                            <span className="text-emerald-700 font-bold truncate max-w-[170px]">2027 presidential election date</span>
                          </div>
                        )}
                        {idx === 1 && (
                          <div className="flex items-center justify-between">
                            <span>SAFE ABSTENTION:</span>
                            <span className="text-emerald-700 font-bold">Opinions are not checked</span>
                          </div>
                        )}
                        {idx === 2 && (
                          <div className="flex items-center justify-between">
                            <span>SAMPLE SOURCE:</span>
                            <span className="text-emerald-700 font-bold">INEC timetable (sample)</span>
                          </div>
                        )}
                        {idx === 3 && (
                          <div className="flex items-center justify-between">
                            <span>OUTCOME:</span>
                            <span className="text-amber-800 font-bold">Illustrative — reviewer approval needed</span>
                          </div>
                        )}
                        {idx === 4 && (
                          <div className="flex items-center justify-between">
                            <span>L2 COMMITMENT:</span>
                            <span className="text-emerald-700 font-bold">Arbitrum (network shown on each proof)</span>
                          </div>
                        )}
                      </div>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        {/* Bottom Interactive Progress Note */}
        <div className="mt-12 flex items-center justify-between text-xs text-neutral-500 border-t border-neutral-200/60 pt-6">
          <div hidden={plainLanguage} className="flex items-center gap-2">
            <span className="w-2 h-2 rounded-full bg-emerald-600 animate-pulse" />
            <span>Illustrative example — not a real verification result</span>
          </div>
          <div className="font-mono text-neutral-500 hidden sm:block">
            {say('ACTIVE STAGE')}: {activePipelineStep + 1} / 5
          </div>
        </div>
      </section>

      {/* =========================================================================
          SECTION 4: AUDIT PROOFS & BLOCKCHAIN (Verifiable Published Reports)
          ========================================================================= */}
      <section id="audit-proofs" className="max-w-7xl mx-auto px-4 sm:px-8 lg:px-12 w-full py-16 sm:py-24 border-b border-neutral-200/80">
        <div className="relative pt-6 sm:pt-10">
          
          {/* Main Card with Brand Green Gradient (Offset from left on desktop so overhanging card stays within content width) */}
          <div className="w-full lg:w-[calc(100%-5rem)] lg:ml-auto bg-gradient-to-br from-emerald-600 via-emerald-700 to-teal-900 rounded-3xl lg:rounded-[36px] shadow-2xl shadow-emerald-950/20 p-6 sm:p-10 lg:p-12 text-white relative border border-emerald-400/20">
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 lg:gap-12 items-center">
              
              {/* Left Column: Tall Animated Infographic Card (Overhanging out from the left of the green div, pure white background) */}
              <div className="lg:col-span-5 lg:-ml-20 relative z-10 flex justify-center">
                <div className="bg-white text-neutral-900 rounded-3xl shadow-[0_25px_60px_-10px_rgba(0,0,0,0.3)] p-5 sm:p-6 border-l-2 border-t border-b border-r-0 border-neutral-200/90 transition-transform hover:-translate-y-1 duration-300 w-full max-w-md lg:max-w-none min-h-[500px] lg:h-[540px] flex flex-col justify-between select-none">
                  
                  {/* Segmented Mode Switcher: Architecture Specification vs. Live Feed */}
                  <div hidden={plainLanguage} className="flex items-center gap-1 p-1 bg-neutral-100 rounded-xl mb-2 text-xs">
                    <button
                      type="button"
                      onClick={() => setAuditMode('architecture')}
                      className={`flex-1 py-1.5 px-2 rounded-lg font-mono text-[10.5px] font-bold transition-all cursor-pointer ${
                        auditMode === 'architecture'
                          ? 'bg-white text-emerald-950 shadow-xs'
                          : 'text-neutral-600 hover:text-neutral-900'
                      }`}
                    >
                      Architecture Model
                    </button>
                    <button
                      type="button"
                      onClick={() => setAuditMode('live')}
                      className={`flex-1 py-1.5 px-2 rounded-lg font-mono text-[10.5px] font-bold transition-all cursor-pointer ${
                        auditMode === 'live'
                          ? 'bg-white text-emerald-950 shadow-xs'
                          : 'text-neutral-600 hover:text-neutral-900'
                      }`}
                    >
                      Live Reports Feed ({reports.length})
                    </button>
                  </div>

                  {auditMode === 'architecture' && !plainLanguage ? (
                    <>
                      {/* Infographic Header: On-Chain Specification Guarantee */}
                      <div className="flex items-center justify-between pb-2.5 border-b border-neutral-100">
                        <div className="flex items-center gap-2">
                          <span className="relative flex h-2.5 w-2.5">
                            <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75" />
                            <span className="relative inline-flex rounded-full h-2.5 w-2.5 bg-emerald-600" />
                          </span>
                          <span className="text-[11px] font-mono font-bold uppercase tracking-wider text-emerald-950">
                            {say('Arbitrum Sepolia 421614 (test) · Arbitrum One 42161')}
                          </span>
                        </div>
                        <span className="text-[9px] font-mono font-bold px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-800 border border-emerald-200">
                          RFC 8785 Specification Preview
                        </span>
                      </div>

                      {/* Infographic Visual: Animated Merkle Tree Diagram */}
                      <div className="my-auto py-2 relative flex flex-col items-center justify-center space-y-2.5">
                        {/* Level 0: Immutable Merkle Root Anchor Node */}
                        <div className="relative group w-full">
                          <div className="absolute -inset-1.5 bg-emerald-500/20 rounded-2xl blur-md animate-pulse" />
                          <div className="relative bg-emerald-950 text-white px-3.5 py-2 rounded-xl border border-emerald-400/40 shadow-lg flex items-center justify-between">
                            <div className="flex items-center gap-2.5">
                              <div className="w-7 h-7 rounded-lg bg-emerald-800/80 flex items-center justify-center text-emerald-300">
                                <Lock className="w-3.5 h-3.5" />
                              </div>
                              <div className="text-left">
                                <div className="text-[9px] font-mono font-bold text-emerald-300 uppercase tracking-widest leading-none">
                                  Deterministic Merkle Anchor
                                </div>
                                <div className="text-xs font-mono font-black text-white tracking-wider mt-0.5">
                                  Root: SHA-256 Merkle Top
                                </div>
                              </div>
                            </div>
                            <div className="flex items-center gap-1 bg-emerald-900/80 px-2 py-0.5 rounded text-[9px] font-mono font-bold text-emerald-300 border border-emerald-700/50">
                              <CheckCircle2 className="w-3 h-3 text-emerald-400" />
                              <span>Immutable</span>
                            </div>
                          </div>
                        </div>

                        {/* Animated Connecting SVG Branches */}
                        <div className="w-full h-8 relative flex justify-center items-center">
                          <svg className="w-56 h-8" viewBox="0 0 224 32" fill="none">
                            <path d="M 112 0 L 112 8 L 48 16 L 48 32" stroke="#10b981" strokeWidth="1.5" strokeOpacity="0.45" strokeDasharray="3 3" />
                            <path d="M 112 0 L 112 8 L 176 16 L 176 32" stroke="#10b981" strokeWidth="1.5" strokeOpacity="0.45" strokeDasharray="3 3" />
                            <circle cx="112" cy="8" r="3" fill="#059669" className="animate-ping" />
                            <circle cx="48" cy="22" r="2" fill="#10b981" />
                            <circle cx="176" cy="22" r="2" fill="#10b981" />
                          </svg>
                        </div>

                        {/* Level 1: Deterministic Canonical Intermediate Hashes */}
                        <div className="grid grid-cols-2 gap-2.5 w-full">
                          <div className="bg-neutral-50 rounded-xl p-2 border border-neutral-200/90 shadow-xs flex items-center gap-2">
                            <div className="w-6 h-6 rounded-lg bg-emerald-100 flex items-center justify-center flex-shrink-0">
                              <FileText className="w-3 h-3 text-emerald-800" />
                            </div>
                            <div className="min-w-0">
                              <div className="text-[8.5px] font-mono font-bold text-neutral-500 uppercase truncate">
                                Canonical Manifest
                              </div>
                              <div className="text-[9.5px] font-mono font-bold text-neutral-900 truncate">
                                RFC 8785 JSON
                              </div>
                              <div className="text-[8px] font-mono text-emerald-700 font-semibold flex items-center gap-1">
                                <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 inline-block" />
                                <span>Canonical form</span>
                              </div>
                            </div>
                          </div>

                          <div className="bg-neutral-50 rounded-xl p-2 border border-neutral-200/90 shadow-xs flex items-center gap-2">
                            <div className="w-6 h-6 rounded-lg bg-teal-100 flex items-center justify-center flex-shrink-0">
                              <Cpu className="w-3 h-3 text-teal-800" />
                            </div>
                            <div className="min-w-0">
                              <div className="text-[8.5px] font-mono font-bold text-neutral-500 uppercase truncate">
                                Evidence Digest
                              </div>
                              <div className="text-[9.5px] font-mono font-bold text-neutral-900 truncate">
                                Cited Sources
                              </div>
                              <div className="text-[8px] font-mono text-teal-700 font-semibold flex items-center gap-1">
                                <span className="w-1.5 h-1.5 rounded-full bg-teal-500 inline-block" />
                                <span>Auditable</span>
                              </div>
                            </div>
                          </div>
                        </div>

                        {/* Level 2: Primary Ground-Truth Evidence Leaves */}
                        <div className="w-full">
                          <div className="text-[8.5px] font-mono font-bold text-neutral-500 uppercase tracking-wider mb-1 text-center">
                            Report Leaves (diagram, not live data)
                          </div>
                          <div className="grid grid-cols-4 gap-1.5 w-full">
                            <div className="bg-white rounded-lg p-1.5 border border-neutral-200/80 shadow-2xs text-center">
                              <div className="text-[8px] font-mono uppercase text-neutral-500 font-bold truncate">Finding</div>
                              <div className="text-[9px] font-mono font-bold text-emerald-700 flex items-center justify-center gap-0.5 mt-0.5">
                                <Check className="w-2.5 h-2.5 text-emerald-600" /> Reviewed
                              </div>
                            </div>
                            <div className="bg-white rounded-lg p-1.5 border border-neutral-200/80 shadow-2xs text-center">
                              <div className="text-[8px] font-mono uppercase text-neutral-500 font-bold truncate">Citations</div>
                              <div className="text-[9px] font-mono font-bold text-emerald-700 flex items-center justify-center gap-0.5 mt-0.5">
                                <Check className="w-2.5 h-2.5 text-emerald-600" /> Approved
                              </div>
                            </div>
                            <div className="bg-white rounded-lg p-1.5 border border-neutral-200/80 shadow-2xs text-center">
                              <div className="text-[8px] font-mono uppercase text-neutral-500 font-bold truncate">Version</div>
                              <div className="text-[9px] font-mono font-bold text-emerald-700 flex items-center justify-center gap-0.5 mt-0.5">
                                <Check className="w-2.5 h-2.5 text-emerald-600" /> History
                              </div>
                            </div>
                            <div className="bg-white rounded-lg p-1.5 border border-neutral-200/80 shadow-2xs text-center">
                              <div className="text-[8px] font-mono uppercase text-neutral-500 font-bold truncate">Timestamp</div>
                              <div className="text-[9px] font-mono font-bold text-emerald-700 flex items-center justify-center gap-0.5 mt-0.5">
                                <Check className="w-2.5 h-2.5 text-emerald-600" /> Published
                              </div>
                            </div>
                          </div>
                        </div>

                        {/* Terminal Proof Code */}
                        <div className="w-full bg-neutral-950 text-emerald-400 p-2.5 rounded-xl font-mono text-[9px] border border-neutral-800 space-y-1">
                          <div className="flex items-center justify-between text-neutral-300 border-b border-neutral-800/80 pb-1">
                            <span className="text-[8.5px] uppercase tracking-wider text-neutral-300">Report Hash Rule</span>
                            <span className="text-emerald-400 font-bold flex items-center gap-1 text-[8.5px]">
                              <CheckCircle2 className="w-2.5 h-2.5" /> Recomputable offline
                            </span>
                          </div>
                          <div className="text-neutral-300 truncate">sha256("ELECTION_REPORT:v1" || 0x00 || rfc8785_bytes)</div>
                          <div className="text-emerald-400/90 text-[8px] leading-tight">
                            Anyone can recompute a published report's hash offline or in the browser and compare it.
                          </div>
                        </div>
                      </div>

                      {/* Infographic Footer: Specification Action */}
                      <div className="pt-2.5 border-t border-neutral-100 bg-emerald-50/70 -mx-5 -mb-5 sm:-mx-6 sm:-mb-6 p-3 sm:p-3.5 rounded-b-3xl flex items-center justify-between">
                        <div className="flex items-center gap-2">
                          <div className="w-7 h-7 rounded-lg bg-emerald-600 text-white flex items-center justify-center shadow-xs flex-shrink-0">
                            <ShieldCheck className="w-4 h-4" />
                          </div>
                          <div>
                            <div className="text-[9.5px] font-mono font-extrabold text-emerald-950 uppercase tracking-wider">
                              RFC 8785 Deterministic Model
                            </div>
                            <div className="text-[8.5px] text-emerald-800 font-mono">
                              Arbitrum L2 Anchor Engine
                            </div>
                          </div>
                        </div>
                        <button
                          type="button"
                          onClick={() => {
                            setSelectedAuditReport(null);
                            setAuditModalOpen(true);
                          }}
                          className="text-[8.5px] font-mono font-bold uppercase tracking-wider px-2.5 py-1 rounded bg-white hover:bg-neutral-50 text-emerald-900 border border-emerald-200 shadow-xs cursor-pointer transition-colors"
                        >
                          Audit Sample Hash
                        </button>
                      </div>
                    </>
                  ) : (
                    /* Live Feed Mode: Authenticated Backend Responses */
                    <div className="flex-1 flex flex-col justify-between py-1">
                      {reports.length > 0 ? (
                        (() => {
                          const latest = reports[0];
                          return (
                            <div className="space-y-4">
                              <div className="flex items-center justify-between pb-2 border-b border-neutral-100">
                                <div className="flex items-center gap-2">
                                  <span className="w-2.5 h-2.5 rounded-full bg-emerald-600 animate-ping" />
                                  <span className="text-[11px] font-mono font-bold uppercase tracking-wider text-emerald-950">
                                    {say('Arbitrum Sepolia 421614 (test) · Arbitrum One 42161')}
                                  </span>
                                </div>
                                <span className="text-[9px] font-mono font-bold px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800 border border-emerald-300">
                                  {say('Live Published Report')}
                                </span>
                              </div>

                              <div className="p-3 bg-neutral-50 rounded-2xl border border-neutral-200 space-y-2">
                                <div className="flex items-center justify-between">
                                  <span className="text-[10px] font-mono font-bold text-neutral-500 uppercase">Report ID</span>
                                  <span className="text-[10px] font-mono text-neutral-800 font-semibold">{latest.report_id.slice(0, 16)}...</span>
                                </div>
                                <div className="text-xs font-bold text-neutral-900 line-clamp-2">
                                  "{latest.claim}"
                                </div>
                                <div className="flex items-center justify-between pt-1 border-t border-neutral-200 text-[11px]">
                                  <LabelBadge label={latest.label} size="sm" />
                                  <span className="font-mono text-[10px] text-neutral-500">
                                    Version v{latest.version}
                                  </span>
                                </div>
                              </div>

                              <div className="p-3 bg-neutral-950 text-emerald-400 rounded-2xl font-mono text-[9px] border border-neutral-800 space-y-1">
                                <div className="text-neutral-500 uppercase text-[8px] font-bold">Canonical RFC 8785 Hash:</div>
                                <div className="text-[9.5px] break-all select-all text-neutral-200">
                                  {latest.integrity?.hash || '0x' + latest.report_id.replace(/-/g, '')}
                                </div>
                                <div className="text-[8px] text-emerald-400 pt-1">
                                  Citations: {latest.evidence?.length || 0} source documents
                                </div>
                              </div>

                              <div className="pt-2 flex justify-end">
                                <button
                                  type="button"
                                  onClick={() => {
                                    setSelectedAuditReport(latest);
                                    setAuditModalOpen(true);
                                  }}
                                  className="w-full py-2 bg-emerald-700 hover:bg-emerald-800 text-white rounded-xl text-xs font-bold flex items-center justify-center gap-1.5 transition-colors cursor-pointer shadow-xs"
                                >
                                  <Lock className="w-3.5 h-3.5" />
                                  <span>{say('Recalculate Hash in Browser')}</span>
                                </button>
                              </div>
                            </div>
                          );
                        })()
                      ) : (
                        <div className="py-12 text-center space-y-3 my-auto">
                          <Lock className="w-8 h-8 text-neutral-300 mx-auto" />
                          <div className="text-xs font-bold text-neutral-700 uppercase tracking-wider">
                            {say('Awaiting Initial Editorial Publication')}
                          </div>
                          <p className="text-[11px] text-neutral-500 max-w-xs mx-auto leading-relaxed">
                            {say('No published reports are available on this instance yet. Once an authorised InfoTrust reviewer approves and publishes a report, its integrity hash and anchoring details will appear here.')}
                          </p>
                          <div className="pt-2">
                            <span className="text-[10px] font-mono px-3 py-1 rounded-full bg-neutral-100 text-neutral-600 border border-neutral-200">
                              {say('Status: Pending Editorial Dispatch')}
                            </span>
                          </div>
                        </div>
                      )}
                    </div>
                  )}

                </div>
              </div>

              {/* Right Column: Title, Evidentiary Notice & Action Button */}
              <div className="lg:col-span-7 space-y-4 lg:pl-6">
                {/* Shortened, Punchy Title */}
                <h2 className="text-2xl sm:text-3xl lg:text-4xl xl:text-5xl font-extrabold text-white tracking-tight leading-tight">
                  {say('Verifiable Published Reports')}
                </h2>

                {/* Shortened, Meaningful Description */}
                <p className="text-sm sm:text-base lg:text-lg text-emerald-50/95 leading-relaxed font-normal">
                  {say("Each published, reviewer-approved report is serialised as canonical RFC 8785 JSON and hashed, and the hashes are batched into Merkle roots for anchoring on Arbitrum (the Arbitrum Sepolia test network or Arbitrum One; each proof names its network). Anyone can recompute a report's hash to check it has not changed since publication.")}
                </p>

                {/* Evidentiary Integrity Notice: Guaranteeing Immutability vs. Factual Truth */}
                <div className="bg-emerald-950/50 border border-emerald-400/30 rounded-2xl p-4 text-xs text-emerald-100/90 leading-relaxed space-y-1">
                  <div className="flex items-center gap-2 font-bold text-emerald-300 uppercase tracking-wider text-[11px]">
                    <ShieldCheck className="w-4 h-4 text-emerald-400" />
                    <span>{say('Evidentiary Notice: Cryptographic Integrity vs. Factual Truth')}</span>
                  </div>
                  <p className="text-[11.5px] text-emerald-100/80">
                    {plainLanguage ? (
                      'The seal only shows if a report was changed. It does not show that the report is right. For that, look at the proof in the report and who approved it.'
                    ) : (
                      <>
                        Hashing (RFC 8785) and Arbitrum anchoring provide <strong>tamper detection</strong>: they show whether a published report has been changed since it was anchored. They do not show that the report is factually correct. Factual accuracy comes from the cited evidence and from an authorised InfoTrust reviewer who checks it and approves the finding before publication.
                      </>
                    )}
                  </p>
                </div>

                {/* Spacing before action button matching top spacing */}
                <div className="pt-4 sm:pt-6 flex flex-wrap items-center gap-3">
                  <button
                    onClick={() => {
                      setSelectedAuditReport(reports.length > 0 ? reports[0] : null);
                      setAuditModalOpen(true);
                    }}
                    className="px-6 py-3 rounded-full bg-white hover:bg-neutral-100 text-emerald-950 font-bold text-xs uppercase tracking-wider transition-all shadow-xl flex items-center gap-2 border border-white/20 cursor-pointer transform hover:scale-105 active:scale-95 group"
                  >
                    <span>{say('Open Audit Explorer')}</span>
                    <ChevronRight className="w-4 h-4 text-emerald-800 transform group-hover:translate-x-1 transition-transform" />
                  </button>
                  <button
                    onClick={() => {
                      setPolicyTopic('cryptographic');
                      setPolicyModalOpen(true);
                    }}
                    className="px-5 py-3 rounded-full bg-emerald-900/60 hover:bg-emerald-900/90 text-white font-semibold text-xs tracking-wider transition-all border border-emerald-400/30 cursor-pointer"
                  >
                    {say('View Cryptographic Charter')}
                  </button>
                </div>
              </div>

            </div>
          </div>

        </div>
      </section>

      {/* =========================================================================
          SECTION 5: TRANSPARENCY & METHODOLOGY
          ========================================================================= */}
      <section id="transparency" className="max-w-7xl mx-auto px-4 sm:px-8 lg:px-12 w-full py-16 sm:py-20 border-b border-neutral-200/80">
        <div className="max-w-3xl mb-10 space-y-2">
          <div className="inline-flex items-center gap-2 text-xs font-bold text-emerald-700 uppercase tracking-wider">
            <CheckCircle2 className="w-4 h-4" />
            <span>{say('Editorial Standards')}</span>
          </div>
          <h2 className="text-2xl sm:text-4xl font-extrabold text-neutral-950 tracking-tight">
            {say('Nonpartisan Verification Principles')}
          </h2>
          <p className="text-sm text-neutral-600 leading-relaxed">
            {say('infoTrust operates under strict nonpartisan evidentiary guidelines:')}
          </p>
        </div>

        {/* Interactive 3-Card Principles Showcase: Matching Video Segmented Card Design & Section 2 Hover Green Shade */}
        <div className="bg-white/95 backdrop-blur-md border border-emerald-200/90 rounded-3xl sm:rounded-[36px] shadow-xl shadow-emerald-950/5 p-3 sm:p-4 mt-8">
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3 sm:gap-4">
            {principlesList.slice(0, 3).map((item, idx) => {
              const isActive = activePrincipleIdx === idx;
              const IconComponent = item.icon;

              return (
                <div
                  key={item.id}
                  onMouseEnter={() => setActivePrincipleIdx(idx)}
                  onClick={() => setActivePrincipleIdx(idx)}
                  className={`p-7 sm:p-8 rounded-2xl sm:rounded-3xl flex flex-col justify-between cursor-pointer transition-all duration-300 group ${
                    isActive
                      ? 'bg-emerald-50/80 border border-emerald-300/80 shadow-xl shadow-emerald-950/10 -translate-y-1'
                      : 'hover:bg-emerald-50/30 border border-transparent hover:border-emerald-200/50'
                  }`}
                >
                  <button
                    type="button"
                    onClick={() => setActivePrincipleIdx(idx)}
                    className="sr-only focus:not-sr-only focus:absolute focus:top-2 focus:left-2 focus:z-30 focus:rounded focus:bg-white focus:px-2 focus:py-1 focus:text-xs focus:font-semibold focus:text-emerald-900"
                  >
                    Show principle: {say(item.title)}
                  </button>
                  <div className="space-y-4">
                    {/* Top Row: Large Monospace Step Number & Tag Pill */}
                    <div className="flex items-center justify-between">
                      <div
                        aria-hidden="true"
                        className={`text-4xl sm:text-5xl font-extrabold tracking-tight font-mono select-none transition-colors ${
                          isActive
                            ? 'text-emerald-700'
                            : 'text-emerald-600 group-hover:text-emerald-700'
                        }`}
                      >
                        {item.num}
                      </div>
                      <span
                        className={`text-[10px] font-mono font-bold uppercase tracking-wider px-2.5 py-1 rounded-full transition-colors ${
                          isActive
                            ? 'bg-white text-emerald-900 border border-emerald-200/80 shadow-xs'
                            : 'bg-neutral-100/80 text-neutral-600 border border-neutral-200/60'
                        }`}
                      >
                        {say(item.tag)}
                      </span>
                    </div>

                    {/* Title & Subtitle */}
                    <div>
                      <h3
                        className={`text-base sm:text-lg font-extrabold tracking-wider uppercase leading-snug transition-colors ${
                          isActive
                            ? 'text-emerald-950'
                            : 'text-neutral-950 group-hover:text-emerald-900'
                        }`}
                      >
                        {say(item.title)}
                      </h3>
                      <p
                        className={`text-xs font-semibold mt-1 transition-colors ${
                          isActive
                            ? 'text-emerald-700'
                            : 'text-neutral-500 group-hover:text-emerald-600'
                        }`}
                      >
                        {say(item.subtitle)}
                      </p>
                    </div>

                    {/* Principle Body Description */}
                    <p className="text-xs sm:text-sm text-neutral-600 leading-relaxed font-normal">
                      {say(item.description)}
                    </p>
                  </div>

                  {/* Bottom Row: Dynamic Brand Accent Bar & Standard Metric Pill */}
                  <div className="pt-8 flex items-center justify-between">
                    <div
                      className={`h-1 rounded-full transition-all duration-300 ${
                        isActive
                          ? 'w-14 bg-emerald-600 shadow-xs'
                          : 'w-8 bg-neutral-200 group-hover:w-12 group-hover:bg-emerald-500'
                      }`}
                    />
                    <span
                      className={`text-[11px] font-mono font-semibold flex items-center gap-1.5 transition-colors ${
                        isActive ? 'text-emerald-800' : 'text-neutral-500 group-hover:text-neutral-700'
                      }`}
                    >
                      <IconComponent className="w-3.5 h-3.5" />
                      <span>{say(item.stat)}</span>
                    </span>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      </section>

      {/* =========================================================================
          SECTION 6: FULLWIDTH LIGHT GREEN CTA & TRANSFORMED FOOTER (Breno Waves)
          ========================================================================= */}
      </main>

      <section className="w-full bg-gradient-to-b from-emerald-300 via-emerald-200 to-emerald-300 pt-16 sm:pt-24 lg:pt-28 pb-0 relative overflow-hidden">
        {/* Subtle luminous background ambient glow */}
        <div
          className="absolute inset-0 pointer-events-none opacity-40 bg-[radial-gradient(ellipse_at_top,_var(--tw-gradient-stops))] from-white via-transparent to-transparent"
          aria-hidden="true"
        />

        {/* CTA Content Container: Matching Attached Reference Layout */}
        <div className="max-w-4xl mx-auto px-4 sm:px-6 text-center space-y-6 pb-16 sm:pb-24 relative z-10">
          <h2 className="text-3xl sm:text-5xl lg:text-6xl font-black text-emerald-950 tracking-tight leading-tight sm:leading-none">
            {say('Your Next Unforgettable Truth Journey Awaits')}
          </h2>

          <p className="text-sm sm:text-base lg:text-lg text-emerald-900/85 font-medium max-w-2xl mx-auto leading-relaxed">
            {say("Don't just consume news—check the claims in it against approved official sources, with every published finding approved by a human reviewer and protected by a verifiable integrity hash.")}
          </p>

          <div className="pt-2 flex justify-center">
            <button
              onClick={onOpenWorkspace}
              className="px-8 py-3.5 bg-neutral-950 hover:bg-neutral-900 text-white font-bold text-sm tracking-wide rounded-xl shadow-xl hover:shadow-2xl transition-all cursor-pointer transform hover:scale-105 active:scale-95 flex items-center gap-2 group"
            >
              <span>{say('Open Verification Workspace')}</span>
              <ArrowRight className="w-4 h-4 text-emerald-400 group-hover:translate-x-1 transition-transform" />
            </button>
          </div>
        </div>

        {/* Transformed Footer: Inset Rounded Sheet with Green Shade BG & Breno Wave Effect */}
        <div className="max-w-7xl mx-auto px-3 sm:px-6 lg:px-8">
          <footer
            role="contentinfo"
            className="relative bg-gradient-to-b from-white/95 via-emerald-50/90 to-emerald-100/70 backdrop-blur-md rounded-t-3xl sm:rounded-t-[40px] border-t-2 border-x border-emerald-300/80 shadow-[0_-25px_60px_-15px_rgba(6,78,59,0.18)] overflow-hidden text-neutral-600 select-none"
          >
            {/* Breno Wave & Water Effect (Bottom third of footer) */}
            <div
              className="footer-wave-body absolute inset-x-0 bottom-0 h-48 pointer-events-none z-0"
              aria-hidden="true"
            />
            <div
              className="footer-wave-surface absolute inset-x-0 bottom-40 h-20 pointer-events-none z-0"
              aria-hidden="true"
            />

            {/* Main Footer Content Grid */}
            <div className="relative z-10 p-7 sm:p-10 lg:p-14">
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-12 gap-8 lg:gap-10 pb-12 border-b border-emerald-200/70">
                {/* Column 1: Brand Emblem & Bio */}
                <div className="lg:col-span-4 space-y-4">
                  <div className="flex items-center gap-3">
                    <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-emerald-600 to-teal-800 flex items-center justify-center text-white shadow-md shadow-emerald-950/20">
                      <ShieldCheck className="w-6 h-6 text-emerald-200" />
                    </div>
                    <span className="text-2xl font-black text-neutral-950 tracking-tight">
                      info<span className="text-emerald-700">Trust</span>
                    </span>
                  </div>

                  <p className="text-xs sm:text-sm text-neutral-600 leading-relaxed max-w-sm">
                    {say('Evidence-based checks of Nigerian election claims, approved by human reviewers, with verifiable integrity hashes for published reports.')}
                  </p>

                  <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-full bg-white/90 border border-emerald-200/90 text-[11px] font-mono text-emerald-900 shadow-xs">
                    <span className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse" />
                    <span>{say('Arbitrum anchoring')}</span>
                  </div>
                </div>

                {/* Column 2: Quick Links */}
                <div className="lg:col-span-2 space-y-3">
                  <h4 className="text-xs font-bold uppercase tracking-wider text-neutral-900">
                    Quick Links
                  </h4>
                  <ul className="space-y-2.5 text-xs text-neutral-600 font-medium">
                    <li>
                      <button
                        onClick={() => window.scrollTo({ top: 0, behavior: 'smooth' })}
                        className="hover:text-emerald-800 transition-colors cursor-pointer"
                      >
                        Home
                      </button>
                    </li>
                    <li>
                      <button
                        onClick={() => scrollToSection('services')}
                        className="hover:text-emerald-800 transition-colors cursor-pointer"
                      >
                        Our Services
                      </button>
                    </li>
                    <li>
                      <button
                        onClick={() => scrollToSection('how-it-works')}
                        className="hover:text-emerald-800 transition-colors cursor-pointer"
                      >
                        FAQ & Methodology
                      </button>
                    </li>
                    <li>
                      <button
                        onClick={() => scrollToSection('audit-proofs')}
                        className="hover:text-emerald-800 transition-colors cursor-pointer"
                      >
                        {say('Audit Proofs')}
                      </button>
                    </li>
                    <li>
                      <button
                        onClick={() => scrollToSection('transparency')}
                        className="hover:text-emerald-800 transition-colors cursor-pointer"
                      >
                        Contact Us
                      </button>
                    </li>
                  </ul>
                </div>

                {/* Column 3: Legal & Policies */}
                <div className="lg:col-span-3 space-y-3">
                  <h4 className="text-xs font-bold uppercase tracking-wider text-neutral-900">
                    Legal & Policies
                  </h4>
                  <ul className="space-y-2.5 text-xs text-neutral-600 font-medium">
                    <li>
                      <button
                        onClick={() => {
                          setPolicyTopic('terms');
                          setPolicyModalOpen(true);
                        }}
                        className="hover:text-emerald-800 transition-colors cursor-pointer text-left"
                      >
                        Terms of Service
                      </button>
                    </li>
                    <li>
                      <button
                        onClick={() => {
                          setPolicyTopic('privacy');
                          setPolicyModalOpen(true);
                        }}
                        className="hover:text-emerald-800 transition-colors cursor-pointer text-left"
                      >
                        Privacy Policy
                      </button>
                    </li>
                    <li>
                      <button
                        onClick={() => {
                          setPolicyTopic('editorial');
                          setPolicyModalOpen(true);
                        }}
                        className="hover:text-emerald-800 transition-colors cursor-pointer text-left"
                      >
                        {say('Editorial Guidelines')}
                      </button>
                    </li>
                    <li>
                      <button
                        onClick={() => {
                          setPolicyTopic('cryptographic');
                          setPolicyModalOpen(true);
                        }}
                        className="hover:text-emerald-800 transition-colors cursor-pointer text-left"
                      >
                        {say('Cryptographic Assurance')}
                      </button>
                    </li>
                    <li>
                      <button
                        onClick={() => {
                          setPolicyTopic('whistleblower');
                          setPolicyModalOpen(true);
                        }}
                        className="hover:text-emerald-800 transition-colors cursor-pointer text-left"
                      >
                        Whistleblower & Civic Shield
                      </button>
                    </li>
                  </ul>
                </div>

                {/* Column 4: Stay Connected */}
                <div className="lg:col-span-3 space-y-3.5">
                  <h4 className="text-xs font-bold uppercase tracking-wider text-neutral-900">
                    Stay Connected
                  </h4>

                  {/* Contact Channels */}
                  <div className="space-y-1.5 text-xs text-neutral-600 font-medium">
                    <div className="flex items-center gap-2">
                      <Mail className="w-3.5 h-3.5 text-emerald-700" />
                      <a href="mailto:support@infotrust.ng" className="hover:text-emerald-800 transition-colors">
                        support@infotrust.ng
                      </a>
                    </div>
                  </div>

                  {/* Social Media Links */}
                  <div className="flex items-center gap-2.5 pt-1 text-neutral-500">
                    <a
                      href="https://twitter.com"
                      target="_blank"
                      rel="noopener noreferrer"
                      aria-label="Twitter"
                      className="p-2 rounded-lg bg-white/80 hover:bg-white text-neutral-600 hover:text-emerald-700 border border-neutral-200/80 shadow-xs transition-all hover:scale-105"
                    >
                      <TwitterIcon className="w-4 h-4" />
                    </a>
                    <a
                      href="https://facebook.com"
                      target="_blank"
                      rel="noopener noreferrer"
                      aria-label="Facebook"
                      className="p-2 rounded-lg bg-white/80 hover:bg-white text-neutral-600 hover:text-emerald-700 border border-neutral-200/80 shadow-xs transition-all hover:scale-105"
                    >
                      <FacebookIcon className="w-4 h-4" />
                    </a>
                    <a
                      href="https://instagram.com"
                      target="_blank"
                      rel="noopener noreferrer"
                      aria-label="Instagram"
                      className="p-2 rounded-lg bg-white/80 hover:bg-white text-neutral-600 hover:text-emerald-700 border border-neutral-200/80 shadow-xs transition-all hover:scale-105"
                    >
                      <InstagramIcon className="w-4 h-4" />
                    </a>
                    <a
                      href="https://github.com/maxchichar/AI-election-hackathon"
                      target="_blank"
                      rel="noopener noreferrer"
                      aria-label="GitHub Repository"
                      className="p-2 rounded-lg bg-white/80 hover:bg-white text-neutral-600 hover:text-emerald-700 border border-neutral-200/80 shadow-xs transition-all hover:scale-105"
                    >
                      <GithubIcon className="w-4 h-4" />
                    </a>
                  </div>
                </div>
              </div>

              {/* Bottom Copyright & Status Bar */}
              <div className="pt-8 flex flex-col sm:flex-row items-center justify-between gap-4 text-xs text-neutral-500">
                <p className="text-center sm:text-left">
                  © 2026 infoTrust. All rights reserved.
                </p>
                <div className="flex items-center gap-4 text-[11px] font-mono">
                  {onOpenA11y && (
                    <button
                      onClick={onOpenA11y}
                      className="hover:text-emerald-800 transition-colors cursor-pointer"
                    >
                      Accessibility
                    </button>
                  )}
                  <span>{say('Arbitrum Sepolia 421614 (test) · Arbitrum One 42161')}</span>
                  <span>{say('RFC 8785 Proofs')}</span>
                </div>
              </div>
            </div>
          </footer>
        </div>
      </section>

      {/* Production Verification & Policy Modals */}
      <AuditProofModal
        isOpen={auditModalOpen}
        onClose={() => setAuditModalOpen(false)}
        report={selectedAuditReport || (reports.length > 0 ? reports[0] : null)}
      />

      <PolicyModal
        isOpen={policyModalOpen}
        onClose={() => setPolicyModalOpen(false)}
        initialTopic={policyTopic}
      />

      <ClaimSubmissionModal
        isOpen={claimModalOpen}
        onClose={() => setClaimModalOpen(false)}
        initialQuery={searchQuery}
      />
    </div>
  );
};
