import test from 'node:test';
import assert from 'node:assert';
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
// Node 22.18+ runs this TypeScript file directly (type stripping).
import { VOICE_UNAVAILABLE_MESSAGE, isVoiceServiceFailure } from '../src/services/voiceAssistant.ts';

test('helpers: service-failure classification', () => {
  assert.ok(isVoiceServiceFailure({ code: 'VOICE_NOT_CONFIGURED', statusCode: 503 }));
  assert.ok(isVoiceServiceFailure({ code: 'NETWORK_ERROR', statusCode: 0 }));
  assert.ok(isVoiceServiceFailure({ code: 'API_ERROR', statusCode: 502 }));
  assert.ok(isVoiceServiceFailure(null));
  assert.ok(!isVoiceServiceFailure({ code: 'UNSUPPORTED_AUDIO_TYPE', statusCode: 415 }));
  assert.match(VOICE_UNAVAILABLE_MESSAGE, /online service required/);
});

// --- source guards over the shipped app -----------------------------------------

const root = fileURLToPath(new URL('..', import.meta.url));

function files(dir) {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    return statSync(path).isDirectory() ? files(path) : [path];
  });
}

const source = (dir) => files(join(root, dir)).filter((f) => /\.(tsx?|jsx?|mjs|json|html)$/.test(f));

test('no browser speech synthesis/recognition or offline speech packs in src/ or public/', () => {
  const banned = /speechSynthesis|SpeechSynthesisUtterance|SpeechRecognition|webkitSpeechRecognition|processLocally|speech ?pack|installLanguagePack|vosk|whisper|sherpa|piper|wake ?word/i;
  const offenders = [...source('src'), ...source('public')].filter((f) => banned.test(readFileSync(f, 'utf8')));
  assert.deepStrictEqual(offenders, []);
});

test('the voice interface is InfoTrust Voice: no speech-provider names or provider badge', () => {
  const offenders = source('src/components/voice').filter((f) =>
    /elevenlabs|eleven labs|gemini|\bscribe\b|snap\.provider/i.test(readFileSync(f, 'utf8'))
  );
  assert.deepStrictEqual(offenders, []);
  const mode = readFileSync(join(root, 'src/components/voice/VoiceMode.tsx'), 'utf8');
  assert.match(mode, />InfoTrust Voice</);
});

test('the voice interface offers no language choice and no experimental languages', () => {
  for (const f of source('src/components/voice')) {
    const text = readFileSync(f, 'utf8');
    assert.doesNotMatch(text, /<select|<option|setLanguage/, `${f} must not render a language selector`);
    assert.doesNotMatch(text, /Pidgin|Yoruba|Hausa|Igbo|experimental|not yet supported/i, f);
  }
  // The language list and the unmounted floating panel that rendered it are gone.
  const shared = readFileSync(join(root, 'src/services/voiceAssistant.ts'), 'utf8');
  assert.doesNotMatch(shared, /VOICE_LANGUAGES|voiceLanguageLabel/);
  assert.ok(!source('src').some((f) => f.endsWith('VoiceAssistantPanel.tsx')));
});
