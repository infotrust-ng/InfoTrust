/**
 * Live-check measurements, kept on this device only. Events hold timings, counts, route
 * reasons and language codes. They never hold audio, transcripts or claim text.
 */
export type VoiceMetric = { t: number; type: string } & Record<string, string | number | boolean>;

const KEY = 'infotrust_voice_metrics_v1';
const LIMIT = 2000;
type Store = Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>;

function median(values: number[]) {
  if (!values.length) return null;
  const sorted = [...values].sort((a, b) => a - b);
  const mid = sorted.length >> 1;
  return sorted.length % 2 ? sorted[mid] : Math.round((sorted[mid - 1] + sorted[mid]) / 2);
}

function timing(values: number[]) {
  return { turns: values.length, median_ms: median(values), slowest_ms: values.length ? Math.max(...values) : null, values_ms: values };
}

export function summarize(events: VoiceMetric[]) {
  const routes = events.filter(e => e.type === 'route');
  const factual = routes.filter(e => Number(e.index) >= 0);
  const readBacks = routes.filter(e => Number(e.index) < 0);
  const fallbacks = factual.filter(e => e.reason !== 'matched');
  const reasons: Record<string, number> = {};
  for (const e of factual) reasons[String(e.reason)] = (reasons[String(e.reason)] ?? 0) + 1;
  const interruptions = events.filter(e => e.type === 'interrupted');
  const tools = events.filter(e => e.type === 'tool');
  const free = events.filter(e => e.type === 'model_turn');
  return {
    sessions: events.filter(e => e.type === 'session_start').length,
    option_a: {
      factual_sentences: factual.length,
      fell_back: fallbacks.length,
      fallback_rate: factual.length ? Math.round((fallbacks.length / factual.length) * 1000) / 10 : null,
      decision: factual.length < 30 ? 'need 30+ factual sentences'
        : fallbacks.length / factual.length > 0.1 ? 'above 10%: switch to Gemini TTS (Option B)' : 'at or below 10%: keep Option A',
      by_reason: reasons,
      read_backs: { total: readBacks.length, fell_back: readBacks.filter(e => e.reason !== 'matched').length },
    },
    latency_user_stop_to_first_audio: timing(events.filter(e => e.type === 'first_audio').map(e => Number(e.ms))),
    latency_qa_return_to_first_fact: timing(events.filter(e => e.type === 'first_checked_speech').map(e => Number(e.ms))),
    interruptions: {
      total: interruptions.length,
      while_assistant_audible: interruptions.filter(e => e.speaking).length,
      echo_suspected: events.filter(e => e.type === 'echo_suspected').length,
    },
    checks: {
      confirmed_lookups: tools.filter(e => e.status === 'checked').length,
      read_backs_requested: tools.filter(e => e.status === 'confirmation_required').length,
      languages_in_order: tools.map(e => String(e.language)),
    },
    model_turns: { total: free.length, with_digits_or_dates: free.filter(e => e.factual_tokens).length },
    fallbacks_to_talk: events.filter(e => e.type === 'talk_fallback').map(e => String(e.reason)),
  };
}

export function makeVoiceMetrics(store?: Store) {
  let events: VoiceMetric[] = [];
  try { events = JSON.parse(store?.getItem(KEY) ?? '[]'); } catch { events = []; }
  if (!Array.isArray(events)) events = [];
  return {
    record(type: string, fields: Record<string, string | number | boolean> = {}) {
      const event = { t: Date.now(), type, ...fields } as VoiceMetric;
      events.push(event);
      if (events.length > LIMIT) events.splice(0, events.length - LIMIT);
      try { store?.setItem(KEY, JSON.stringify(events)); } catch { /* memory only */ }
      console.info('voice.metric', JSON.stringify(event));
    },
    report: () => summarize(events),
    events: () => [...events],
    clear() {
      events = [];
      try { store?.removeItem(KEY); } catch { /* memory only */ }
    },
  };
}
export type VoiceMetrics = ReturnType<typeof makeVoiceMetrics>;
