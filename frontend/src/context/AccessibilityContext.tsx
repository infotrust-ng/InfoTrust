import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react';
import { plainText } from '../lib/plainLanguage';
import { safeStorage } from '../lib/safeStorage';
import { defaultApiClient } from '../services/api';
import { LevelSource, RecorderLike, VOICE_UNAVAILABLE_MESSAGE, isVoiceServiceFailure } from '../services/voiceAssistant';
import { createMicRecorder, voiceCaptureSupported } from '../services/voiceRecorder';

export type FontSizeOption = 'normal' | 'large' | 'larger';
export type VoiceInputPhase = 'idle' | 'requesting' | 'recording' | 'transcribing';

interface AccessibilityContextType {
  fontSize: FontSizeOption;
  highContrast: boolean;
  reducedMotion: boolean;
  dyslexicFont: boolean;
  /** Simple wording. On unless the visitor chooses the technical wording. */
  plainLanguage: boolean;
  /** True while the microphone is recording or the recording is being transcribed online. */
  isListening: boolean;
  /** Finer state of the same voice input, for the inline waveform. */
  voicePhase: VoiceInputPhase;
  /** The analyser of the microphone stream being recorded (same stream, no second capture), or null. */
  getVoiceLevel: () => LevelSource | null;
  /** Discards the current voice input: releases the microphone, uploads nothing. */
  cancelListening: () => void;
  /** Microphone capture is possible; transcription itself always needs the online service. */
  recognitionSupported: boolean;
  setFontSize: (size: FontSizeOption) => void;
  toggleHighContrast: () => void;
  toggleReducedMotion: () => void;
  toggleDyslexicFont: () => void;
  togglePlainLanguage: () => void;
  startListening: (onResult: (transcript: string) => void, onError?: (err: string) => void) => void;
  stopListening: () => void;
  resetAccessibility: () => void;
}

const AccessibilityContext = createContext<AccessibilityContextType | undefined>(undefined);

const STORAGE_KEYS = {
  FONT_SIZE: 'elec_a11y_font_size',
  HIGH_CONTRAST: 'elec_a11y_high_contrast',
  REDUCED_MOTION: 'elec_a11y_reduced_motion',
  DYSLEXIC_FONT: 'elec_a11y_dyslexic_font',
  TECHNICAL_WORDING: 'elec_a11y_technical_wording',
};

export const AccessibilityProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  // 1. Font Size State
  const [fontSize, setFontSizeState] = useState<FontSizeOption>(() => {
    return (safeStorage.get(STORAGE_KEYS.FONT_SIZE) as FontSizeOption) || 'normal';
  });

  // 2. High Contrast State
  const [highContrast, setHighContrast] = useState<boolean>(() => {
    return safeStorage.get(STORAGE_KEYS.HIGH_CONTRAST) === 'true';
  });

  // 3. Reduced Motion (check system preference first)
  const [reducedMotion, setReducedMotion] = useState<boolean>(() => {
    const stored = safeStorage.get(STORAGE_KEYS.REDUCED_MOTION);
    if (stored !== null) return stored === 'true';
    if (typeof window !== 'undefined' && window.matchMedia) {
      return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    }
    return false;
  });

  // 4. Dyslexia-friendly Font
  const [dyslexicFont, setDyslexicFont] = useState<boolean>(() => {
    return safeStorage.get(STORAGE_KEYS.DYSLEXIC_FONT) === 'true';
  });

  // 5. Plain Language Mode
  const [plainLanguage, setPlainLanguage] = useState<boolean>(() => {
    return safeStorage.get(STORAGE_KEYS.TECHNICAL_WORDING) !== 'true';
  });

  // 6. Voice input: ONLINE transcription only (no browser speech recognition).
  const [isListening, setIsListening] = useState<boolean>(false);
  const [voicePhase, setVoicePhase] = useState<VoiceInputPhase>('idle');
  const recorderRef = useRef<RecorderLike | null>(null);
  const callbacksRef = useRef<{ onResult: (t: string) => void; onError?: (e: string) => void } | null>(null);
  const autoStopRef = useRef<number | null>(null);
  const recognitionSupported = voiceCaptureSupported();
  const getVoiceLevel = useCallback(() => recorderRef.current?.level ?? null, []);

  // Apply DOM classes on root element
  useEffect(() => {
    const root = document.documentElement;

    // Font scaling
    root.classList.remove('font-scale-lg', 'font-scale-xl');
    if (fontSize === 'large') root.classList.add('font-scale-lg');
    if (fontSize === 'larger') root.classList.add('font-scale-xl');

    // High contrast
    if (highContrast) {
      root.classList.add('theme-high-contrast');
    } else {
      root.classList.remove('theme-high-contrast');
    }

    // Reduced motion
    if (reducedMotion) {
      root.classList.add('reduced-motion');
    } else {
      root.classList.remove('reduced-motion');
    }

    // Dyslexic font
    if (dyslexicFont) {
      root.classList.add('font-dyslexic');
    } else {
      root.classList.remove('font-dyslexic');
    }
  }, [fontSize, highContrast, reducedMotion, dyslexicFont]);

  // Setters with persistent storage
  const setFontSize = (size: FontSizeOption) => {
    setFontSizeState(size);
    safeStorage.set(STORAGE_KEYS.FONT_SIZE, size);
  };

  const toggleHighContrast = () => {
    setHighContrast((prev) => {
      const next = !prev;
      safeStorage.set(STORAGE_KEYS.HIGH_CONTRAST, String(next));
      return next;
    });
  };

  const toggleReducedMotion = () => {
    setReducedMotion((prev) => {
      const next = !prev;
      safeStorage.set(STORAGE_KEYS.REDUCED_MOTION, String(next));
      return next;
    });
  };

  const toggleDyslexicFont = () => {
    setDyslexicFont((prev) => {
      const next = !prev;
      safeStorage.set(STORAGE_KEYS.DYSLEXIC_FONT, String(next));
      return next;
    });
  };

  const togglePlainLanguage = () => {
    setPlainLanguage((prev) => {
      const next = !prev;
      safeStorage.set(STORAGE_KEYS.TECHNICAL_WORDING, String(!next));
      return next;
    });
  };

  const resetAccessibility = () => {
    setFontSize('normal');
    setHighContrast(false);
    setReducedMotion(false);
    setDyslexicFont(false);
    setPlainLanguage(true);
    safeStorage.set(STORAGE_KEYS.TECHNICAL_WORDING, 'false');
    cancelListening();
  };

  const clearAutoStop = () => {
    if (autoStopRef.current !== null) window.clearTimeout(autoStopRef.current);
    autoStopRef.current = null;
  };

  // Every start opens a new session; a stale callback from an earlier session
  // (permission prompt answered late, transcription finishing after a cancel)
  // checks its session id and changes nothing.
  const sessionRef = useRef(0);
  const recordingRef = useRef(false);
  const transcribingRef = useRef(false);

  const cancelListening = () => {
    sessionRef.current += 1;
    clearAutoStop();
    recorderRef.current?.cancel();
    recorderRef.current = null;
    recordingRef.current = false;
    transcribingRef.current = false;
    callbacksRef.current = null;
    setIsListening(false);
    setVoicePhase('idle');
  };

  // Records from the microphone; stopListening() (or a 20 s limit) sends the
  // audio to the backend for online transcription. No offline fallback.
  const startListening = (onResult: (transcript: string) => void, onError?: (err: string) => void) => {
    if (recorderRef.current || transcribingRef.current) return; // one voice input at a time
    const recorder = navigator.onLine ? createMicRecorder() : null;
    if (!recorder) {
      if (onError) onError(VOICE_UNAVAILABLE_MESSAGE);
      return;
    }
    const session = ++sessionRef.current;
    recorderRef.current = recorder;
    recordingRef.current = false;
    callbacksRef.current = { onResult, onError };
    setIsListening(true);
    setVoicePhase('requesting');
    recorder.start().then(
      () => {
        if (sessionRef.current !== session) {
          recorder.cancel(); // stopped or cancelled while the permission prompt was open
          return;
        }
        recordingRef.current = true;
        setVoicePhase('recording');
        autoStopRef.current = window.setTimeout(() => stopListening(), 20000);
      },
      () => {
        if (sessionRef.current !== session) return;
        recorderRef.current = null;
        callbacksRef.current = null;
        setIsListening(false);
        setVoicePhase('idle');
        if (onError) onError('Microphone access is blocked. Allow the microphone for this site, then try again.');
      }
    );
  };

  const stopListening = () => {
    const recorder = recorderRef.current;
    const callbacks = callbacksRef.current;
    if (!recorder || !callbacks) return;
    if (!recordingRef.current) {
      // Still waiting for permission: nothing was recorded, so just cancel.
      cancelListening();
      return;
    }
    clearAutoStop();
    const session = sessionRef.current;
    recorderRef.current = null;
    recordingRef.current = false;
    callbacksRef.current = null;
    transcribingRef.current = true;
    setVoicePhase('transcribing');
    recorder
      .stop()
      .then(async (rec) => {
        if (sessionRef.current !== session) return; // cancelled: never upload
        const res = await defaultApiClient.transcribeVoice(rec.audio, rec.mimeType, rec.durationMs, null);
        if (sessionRef.current !== session) return;
        const transcript = res.data.transcript.trim();
        if (transcript) callbacks.onResult(transcript);
        else if (callbacks.onError) callbacks.onError("I didn't catch any speech. Please try again.");
      })
      .catch((err) => {
        if (sessionRef.current !== session) return;
        if (callbacks.onError) {
          callbacks.onError(
            isVoiceServiceFailure(err) ? VOICE_UNAVAILABLE_MESSAGE : "Sorry, that recording couldn't be used. Please try again."
          );
        }
      })
      .finally(() => {
        if (sessionRef.current !== session) return;
        transcribingRef.current = false;
        setIsListening(false);
        setVoicePhase('idle');
      });
  };

  // The provider outlives the views; never leave the microphone on when it unmounts.
  useEffect(() => () => {
    sessionRef.current += 1;
    if (autoStopRef.current !== null) window.clearTimeout(autoStopRef.current);
    autoStopRef.current = null;
    recorderRef.current?.cancel();
    recorderRef.current = null;
    callbacksRef.current = null;
  }, []);

  return (
    <AccessibilityContext.Provider
      value={{
        fontSize,
        highContrast,
        reducedMotion,
        dyslexicFont,
        plainLanguage,
        isListening,
        voicePhase,
        getVoiceLevel,
        cancelListening,
        recognitionSupported,
        setFontSize,
        toggleHighContrast,
        toggleReducedMotion,
        toggleDyslexicFont,
        togglePlainLanguage,
        startListening,
        stopListening,
        resetAccessibility,
      }}
    >
      {children}
    </AccessibilityContext.Provider>
  );
};

export const useAccessibility = (): AccessibilityContextType => {
  const context = useContext(AccessibilityContext);
  if (!context) {
    throw new Error('useAccessibility must be used within an AccessibilityProvider');
  }
  return context;
};

/** Returns `say(text)`: the simple version of a page text unless technical wording is on. */
export const useSay = () => {
  const { plainLanguage } = useAccessibility();
  return (text: string) => plainText(text, plainLanguage);
};
