// Pure helpers for the reviewer "Evidence documents" panel. Kept free of
// React and of runtime imports so they can be unit-tested directly by node.
import type {
  DocumentApprovalRequest,
  ElectionType,
  EvidenceRanking,
  EvidenceRankingItem,
  ReviewDocumentDetail,
} from '../types/api';

export const ELECTION_TYPES: readonly ElectionType[] = [
  'presidential',
  'governorship',
  'senatorial',
  'house_of_representatives',
  'state_house_of_assembly',
  'local_government',
  'bye_election',
  'general',
];

export const DIGEST_PATTERN = /^[a-f0-9]{64}$/;

export function isElectionType(value: string): value is ElectionType {
  return (ELECTION_TYPES as readonly string[]).includes(value);
}

export interface InitialScope {
  jurisdiction: string;
  electionType: ElectionType | '';
  /** Why the form was filled in for the reviewer; null when it was not. */
  suggestedBecause: string | null;
}

/**
 * What the approval form starts with: a scope already on the document wins, then the
 * server's suggestion, then the national default with no election type chosen.
 */
export function initialScope(detail: Pick<ReviewDocumentDetail, 'representation' | 'suggested_scope'> | null): InitialScope {
  const rep = detail?.representation;
  const hint = detail?.suggested_scope;
  const repType = rep?.election_type && isElectionType(rep.election_type) ? rep.election_type : '';
  if (rep?.jurisdiction && repType) return { jurisdiction: rep.jurisdiction, electionType: repType, suggestedBecause: null };
  if (hint && hint.jurisdiction.trim() && isElectionType(hint.election_type)) {
    return { jurisdiction: hint.jurisdiction, electionType: hint.election_type, suggestedBecause: hint.reason || null };
  }
  return { jurisdiction: rep?.jurisdiction || 'nigeria', electionType: repType, suggestedBecause: null };
}

/**
 * When the server recorded an approval or rejection, in the reviewer's own words of
 * date and time ("23 Dec 2026, 11:13"). Null when the time is missing or unreadable.
 */
export function formatRecordedAt(iso: string | null | undefined, locale?: string, timeZone?: string): string | null {
  if (!iso) return null;
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return null;
  return date.toLocaleString(locale, { dateStyle: 'medium', timeStyle: 'short', ...(timeZone ? { timeZone } : {}) });
}

export interface ApprovalInput {
  jurisdiction: string;
  electionType: string;
}

export type ApprovalBuildResult =
  | { ok: true; body: DocumentApprovalRequest }
  | { ok: false; error: string };

/** Build the exact approve body for the version that was displayed. The digest
 * and series identity always come from the loaded detail, never from input. */
export function buildApprovalBody(
  detail: ReviewDocumentDetail,
  input: ApprovalInput
): ApprovalBuildResult {
  const { representation, review_digest } = detail;
  if (!DIGEST_PATTERN.test(review_digest)) {
    return { ok: false, error: 'The review digest for this document is missing or malformed. Reload it.' };
  }
  if (!representation.series_key || representation.version_number == null) {
    return {
      ok: false,
      error: 'This document has no series key or version number, so it cannot be approved from this screen.',
    };
  }
  const jurisdiction = input.jurisdiction.trim().toLowerCase();
  if (!jurisdiction) {
    return { ok: false, error: 'Jurisdiction is required.' };
  }
  if (!isElectionType(input.electionType)) {
    return { ok: false, error: 'Select an election type.' };
  }
  return {
    ok: true,
    body: {
      expected_review_digest: review_digest,
      scope: {
        series_key: representation.series_key,
        version_number: representation.version_number,
        jurisdiction,
        election_type: input.electionType,
        // In use from the moment of approval, which the server records itself.
        effective_from: null,
        effective_until: null,
        replacement_only: false,
      },
    },
  };
}


export type QueueOrder = 'rank' | 'oldest';

/** Ranking items by document id. A malformed or missing reply gives none, so the
 * queue falls back to its own oldest-first order instead of breaking. */
export function rankingById(ranking: EvidenceRanking | null | undefined): Record<string, EvidenceRankingItem> {
  const items = Array.isArray(ranking?.items) ? ranking.items : [];
  const byId: Record<string, EvidenceRankingItem> = {};
  for (const item of items) {
    if (item && typeof item.document_id === 'string' && Number.isFinite(item.score)) byId[item.document_id] = item;
  }
  return byId;
}

/** The queue in display order. By rank: highest score first, ties and unranked
 * pages keep the queue's oldest-first order. Never adds or drops an id. */
export function orderQueue(ids: string[], byId: Record<string, EvidenceRankingItem>, order: QueueOrder): string[] {
  if (order === 'oldest') return [...ids];
  const position = new Map(ids.map((id, i) => [id, i]));
  return [...ids].sort((a, b) => {
    const ra = byId[a];
    const rb = byId[b];
    if (ra && rb && ra.score !== rb.score) return rb.score - ra.score;
    if (ra && !rb) return -1;
    if (rb && !ra) return 1;
    return (position.get(a) ?? 0) - (position.get(b) ?? 0);
  });
}
