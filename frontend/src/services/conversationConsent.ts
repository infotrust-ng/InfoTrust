/** Used only after the host has established eligibility for its adult demo. */
export const AUDIO_CONSENT = 'For adults 18 and over: send your voice to Google for this conversation? Google may use it to improve its services.';
const key = 'infotrust_google_voice_choice_v1';

export async function conversationConsent(
  eligible: boolean, store: Pick<Storage, 'getItem' | 'setItem'> | undefined,
  prompt: (line: string, signal: AbortSignal) => Promise<'allow' | 'decline' | undefined> = askAudioConsent,
  signal: AbortSignal,
) {
  if (!eligible || signal.aborted) return false;
  let saved;
  try { saved = store?.getItem(key); } catch { /* Ask on this device if storage is unavailable. */ }
  if (saved === 'allow' || saved === 'decline') return saved === 'allow';
  const choice = await prompt(AUDIO_CONSENT, signal);
  if (signal.aborted || !choice) return false;
  try { store?.setItem(key, choice); } catch { /* The explicit choice still covers this session. */ }
  return choice === 'allow';
}

/** The only extra visual in an eligible host is this first-use choice. Escape dismisses it. */
export async function askAudioConsent(line: string, signal: AbortSignal): Promise<'allow' | 'decline' | undefined> {
  if (signal.aborted) return;
  const { makeSpeaker } = await import('./readerAudio.ts');
  if (signal.aborted) return;
  const speaker = makeSpeaker();
  const dialog = document.createElement('dialog');
  const label = document.createElement('p');
  label.textContent = line;
  label.id = 'infotrust-audio-consent';
  dialog.setAttribute('aria-labelledby', label.id);
  dialog.append(label);
  for (const [choice, text] of [['decline', 'Keep using Talk'], ['allow', 'Allow audio']]) {
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = text;
    button.onclick = () => dialog.close(choice);
    dialog.append(button);
  }
  // The first button gets focus. Enter cannot accidentally consent on opening.
  document.body.append(dialog);
  const abort = () => { if (dialog.open) dialog.close(); };
  try {
    const closed = new Promise<void>(resolve => dialog.addEventListener('close', () => resolve(), { once: true }));
    dialog.showModal();
    signal.addEventListener('abort', abort, { once: true });
    speaker.speak(line, 'en-NG', () => {}, () => {}, 1, () => {});
    await closed;
    if (!signal.aborted && (dialog.returnValue === 'allow' || dialog.returnValue === 'decline')) return dialog.returnValue;
  } finally {
    signal.removeEventListener('abort', abort);
    speaker.cancel();
    dialog.remove();
  }
}
