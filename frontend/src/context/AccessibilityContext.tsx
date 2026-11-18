import React, { createContext, useContext, useEffect, useState } from 'react';

export type FontSizeOption = 'normal' | 'large' | 'larger';

interface AccessibilityContextType {
  fontSize: FontSizeOption;
  highContrast: boolean;
  reducedMotion: boolean;
  dyslexicFont: boolean;
  plainLanguage: boolean;
  isSpeaking: boolean;
  currentlySpeakingText: string | null;
  isListening: boolean;
  speechSupported: boolean;
  recognitionSupported: boolean;
  setFontSize: (size: FontSizeOption) => void;
  toggleHighContrast: () => void;
  toggleReducedMotion: () => void;
  toggleDyslexicFont: () => void;
  togglePlainLanguage: () => void;
  speak: (text: string, lang?: string) => void;
  stopSpeaking: () => void;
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

  // 6. Speech Synthesis (TTS) State
  const [isSpeaking, setIsSpeaking] = useState<boolean>(false);
  const [currentlySpeakingText, setCurrentlySpeakingText] = useState<string | null>(null);
  const speechSupported = typeof window !== 'undefined' && 'speechSynthesis' in window;

  // 7. Speech Recognition (STT) State
  const [isListening, setIsListening] = useState<boolean>(false);
  const [recognitionInstance, setRecognitionInstance] = useState<any>(null);
  const recognitionSupported =
    typeof window !== 'undefined' &&
    !!((window as any).SpeechRecognition || (window as any).webkitSpeechRecognition);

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
    stopSpeaking();
    stopListening();
  };

  // Text-to-Speech implementation
  const speak = (text: string, lang = 'en-NG') => {
    if (!speechSupported) return;

    window.speechSynthesis.cancel(); // Stop any pending audio

    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = lang;
    utterance.rate = 0.95; // Slightly slower pace for clearer comprehension

    utterance.onstart = () => {
      setIsSpeaking(true);
      setCurrentlySpeakingText(text);
    };

    utterance.onend = () => {
      setIsSpeaking(false);
      setCurrentlySpeakingText(null);
    };

    utterance.onerror = () => {
      setIsSpeaking(false);
      setCurrentlySpeakingText(null);
    };

    window.speechSynthesis.speak(utterance);
  };

  const stopSpeaking = () => {
    if (speechSupported) {
      window.speechSynthesis.cancel();
      setIsSpeaking(false);
      setCurrentlySpeakingText(null);
    }
  };

  // Speech-to-Text implementation
  const startListening = (onResult: (transcript: string) => void, onError?: (err: string) => void) => {
    if (!recognitionSupported) {
      if (onError) onError('Speech recognition is not supported in this browser.');
      return;
    }

    try {
      const SpeechRecognition =
        (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
      const recognition = new SpeechRecognition();
      recognition.lang = 'en-NG';
      recognition.continuous = false;
      recognition.interimResults = false;

      recognition.onstart = () => {
        setIsListening(true);
      };

      recognition.onresult = (event: any) => {
        const transcript = event.results[0][0].transcript;
        if (transcript) {
          onResult(transcript);
        }
        setIsListening(false);
      };

      recognition.onerror = (event: any) => {
        setIsListening(false);
        if (onError) onError(event.error || 'Speech input error');
      };

      recognition.onend = () => {
        setIsListening(false);
      };

      setRecognitionInstance(recognition);
      recognition.start();
    } catch (e: any) {
      setIsListening(false);
      if (onError) onError(e?.message || 'Failed to start microphone');
    }
  };

  const stopListening = () => {
    if (recognitionInstance) {
      try {
        recognitionInstance.stop();
      } catch {
        // Ignore stop error
      }
      setIsListening(false);
      setRecognitionInstance(null);
    }
  };

  return (
    <AccessibilityContext.Provider
      value={{
        fontSize,
        highContrast,
        reducedMotion,
        dyslexicFont,
        plainLanguage,
        isSpeaking,
        currentlySpeakingText,
        isListening,
        speechSupported,
        recognitionSupported,
        setFontSize,
        toggleHighContrast,
        toggleReducedMotion,
        toggleDyslexicFont,
        togglePlainLanguage,
        speak,
        stopSpeaking,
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
