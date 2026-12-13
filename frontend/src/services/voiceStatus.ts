/**
 * Voice capability loading.
 *
 * The 404 "not deployed" mapping lives in `ApiClient.getVoiceStatus`, next to
 * the other HTTP semantics; this module keeps the UI-facing helpers.
 */
import { defaultApiClient } from './api';
import type { VoiceStatus } from '../types/api';

export async function loadVoiceStatus(): Promise<VoiceStatus> {
  return (await defaultApiClient.getVoiceStatus()).data;
}

/** True when the API and the bundle agree that the voice service exists. */
export function voiceServiceDeployed(status: VoiceStatus): boolean {
  return status.code !== 'VOICE_NOT_DEPLOYED';
}
