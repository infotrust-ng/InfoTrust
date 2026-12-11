import React, { createContext, useContext, useEffect, useRef, useState } from 'react';
import { defaultApiClient } from '../services/api';
import { RecorderLike, VOICE_UNAVAILABLE_MESSAGE, isVoiceServiceFailure } from '../services/voiceAssistant';
import { createMicRecorder, voiceCaptureSupported } from '../services/voiceRecorder';

export type FontSizeOption = 'normal' | 'large' | 'larger';

interface AccessibilityContextType {
  fontSize: FontSizeOption;
  highContrast: boolean;
  reducedMotion: boolean;
  dyslexicFont: boolean;
  plainLanguage: boolean;
  /** True while the microphone is recording or the recording is being transcribed online. */
  isListening: boolean;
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
  PLAIN_LANGUAGE: 'elec_a11y_plain_language',
};

export const AccessibilityProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  // 1. Font Size State
  const [fontSize, setFontSizeState] = useState<FontSizeOption>(() => {
    return (localStorage.getItem(STORAGE_KEYS.FONT_SIZE) as FontSizeOption) || 'normal';
  });

  // 2. High Contrast State
  const [highContrast, setHighContrast] = useState<boolean>(() => {
    return localStorage.getItem(STORAGE_KEYS.HIGH_CONTRAST) === 'true';
  });

  // 3. Reduced Motion (check system preference first)
  const [reducedMotion, setReducedMotion] = useState<boolean>(() => {
    const stored = localStorage.getItem(STORAGE_KEYS.REDUCED_MOTION);
    if (stored !== null) return stored === 'true';
    if (typeof window !== 'undefined' && window.matchMedia) {
      return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    }
    return false;
  });

  // 4. Dyslexia-friendly Font
  const [dyslexicFont, setDyslexicFont] = useState<boolean>(() => {
    return localStorage.getItem(STORAGE_KEYS.DYSLEXIC_FONT) === 'true';
  });

  // 5. Plain Language Mode
  const [plainLanguage, setPlainLanguage] = useState<boolean>(() => {
    return localStorage.getItem(STORAGE_KEYS.PLAIN_LANGUAGE) === 'true';
  });

  // 6. Voice input: ONLINE transcription only (no browser speech recognition).
  const [isListening, setIsListening] = useState<boolean>(false);
  const recorderRef = useRef<RecorderLike | null>(null);
  const callbacksRef = useRef<{ onResult: (t: string) => void; onError?: (e: string) => void } | null>(null);
  const autoStopRef = useRef<number | null>(null);
  const recognitionSupported = voiceCaptureSupported();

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
    localStorage.setItem(STORAGE_KEYS.FONT_SIZE, size);
  };

  const toggleHighContrast = () => {
    setHighContrast((prev) => {
      const next = !prev;
      localStorage.setItem(STORAGE_KEYS.HIGH_CONTRAST, String(next));
      return next;
    });
  };

  const toggleReducedMotion = () => {
    setReducedMotion((prev) => {
      const next = !prev;
      localStorage.setItem(STORAGE_KEYS.REDUCED_MOTION, String(next));
      return next;
    });
  };

  const toggleDyslexicFont = () => {
    setDyslexicFont((prev) => {
      const next = !prev;
      localStorage.setItem(STORAGE_KEYS.DYSLEXIC_FONT, String(next));
      return next;
    });
  };

  const togglePlainLanguage = () => {
    setPlainLanguage((prev) => {
      const next = !prev;
      localStorage.setItem(STORAGE_KEYS.PLAIN_LANGUAGE, String(next));
      return next;
    });
  };

  const resetAccessibility = () => {
    setFontSize('normal');
    setHighContrast(false);
    setReducedMotion(false);
    setDyslexicFont(false);
    setPlainLanguage(false);
    cancelListening();
  };

  const clearAutoStop = () => {
    if (autoStopRef.current !== null) window.clearTimeout(autoStopRef.current);
    autoStopRef.current = null;
  };

  const cancelListening = () => {
    clearAutoStop();
    recorderRef.current?.cancel();
    recorderRef.current = null;
    callbacksRef.current = null;
    setIsListening(false);
  };

  // Records from the microphone; stopListening() (or a 20 s limit) sends the
  // audio to the backend for online transcription. No offline fallback.
  const startListening = (onResult: (transcript: string) => void, onError?: (err: string) => void) => {
    if (recorderRef.current) return;
    const recorder = navigator.onLine ? createMicRecorder() : null;
    if (!recorder) {
      if (onError) onError(VOICE_UNAVAILABLE_MESSAGE);
      return;
    }
    recorderRef.current = recorder;
    callbacksRef.current = { onResult, onError };
    setIsListening(true);
    recorder.start().then(
      () => {
        autoStopRef.current = window.setTimeout(() => stopListening(), 20000);
      },
      () => {
        recorderRef.current = null;
        callbacksRef.current = null;
        setIsListening(false);
        if (onError) onError('Microphone access is blocked. Allow the microphone for this site, then try again.');
      }
    );
  };

  const stopListening = () => {
    clearAutoStop();
    const recorder = recorderRef.current;
    const callbacks = callbacksRef.current;
    recorderRef.current = null;
    callbacksRef.current = null;
    if (!recorder || !callbacks) {
      setIsListening(false);
      return;
    }
    recorder
      .stop()
      .then(async (rec) => {
        const res = await defaultApiClient.transcribeVoice(rec.audio, rec.mimeType, rec.durationMs, null);
        const transcript = res.data.transcript.trim();
        if (transcript) callbacks.onResult(transcript);
        else if (callbacks.onError) callbacks.onError("I didn't catch any speech. Please try again.");
      })
      .catch((err) => {
        if (callbacks.onError) {
          callbacks.onError(
            isVoiceServiceFailure(err) ? VOICE_UNAVAILABLE_MESSAGE : "Sorry, that recording couldn't be used. Please try again."
          );
        }
      })
      .finally(() => setIsListening(false));
  };

  return (
    <AccessibilityContext.Provider
      value={{
        fontSize,
        highContrast,
        reducedMotion,
        dyslexicFont,
        plainLanguage,
        isListening,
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
