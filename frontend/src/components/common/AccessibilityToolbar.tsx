import React, { useState, useEffect, useRef } from 'react';
import { useAccessibility, FontSizeOption } from '../../context/AccessibilityContext';
import {
  Eye,
  Type,
  Volume2,
  VolumeX,
  Sparkles,
  RotateCcw,
  X,
  Check,
  Shield,
  HelpCircle,
} from 'lucide-react';

interface AccessibilityToolbarProps {
  isOpen: boolean;
  onClose: () => void;
}

export const AccessibilityToolbar: React.FC<AccessibilityToolbarProps> = ({ isOpen, onClose }) => {
  const {
    fontSize,
    setFontSize,
    highContrast,
    toggleHighContrast,
    reducedMotion,
    toggleReducedMotion,
    dyslexicFont,
    toggleDyslexicFont,
    plainLanguage,
    togglePlainLanguage,
    isSpeaking,
    speak,
    stopSpeaking,
    resetAccessibility,
  } = useAccessibility();

  const modalRef = useRef<HTMLDivElement>(null);
  const closeButtonRef = useRef<HTMLButtonElement>(null);

  // Close on Escape key & focus management
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && isOpen) {
        onClose();
      }
    };

    if (isOpen) {
      window.addEventListener('keydown', handleKeyDown);
      closeButtonRef.current?.focus();
      document.body.style.overflow = 'hidden';
    }

    return () => {
      window.removeEventListener('keydown', handleKeyDown);
      document.body.style.overflow = 'unset';
    };
  }, [isOpen, onClose]);

  if (!isOpen) return null;

  const fontOptions: { id: FontSizeOption; label: string; desc: string }[] = [
    { id: 'normal', label: '100%', desc: 'Default' },
    { id: 'large', label: '115%', desc: 'Large' },
    { id: 'larger', label: '130%', desc: 'Extra Large' },
  ];

  const handleTestSpeech = () => {
    if (isSpeaking) {
      stopSpeaking();
    } else {
      speak(
        'Electoral Verify accessibility is active. All Nigerian election fact-checks and cryptographic proofs are verified for every citizen.',
        'en-NG'
      );
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-neutral-950/50 backdrop-blur-xs animate-in fade-in duration-150"
      role="dialog"
      aria-modal="true"
      aria-labelledby="a11y-modal-title"
    >
      <div
        ref={modalRef}
        className="w-full max-w-lg bg-white rounded-3xl shadow-2xl border border-neutral-200/90 overflow-hidden flex flex-col text-neutral-900 animate-in zoom-in-95 duration-150"
      >
        {/* Header */}
        <div className="flex items-center justify-between px-6 py-4 border-b border-neutral-100 bg-emerald-50/50">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-xl bg-emerald-600 text-white flex items-center justify-center">
              <Eye className="w-4 h-4" />
            </div>
            <div>
              <h2 id="a11y-modal-title" className="font-bold text-sm text-neutral-950">
                Accessibility & Inclusivity Preferences
              </h2>
              <p className="text-[11px] text-neutral-500">
                WCAG 2.2 AA/AAA & Nigeria Disability Act 2018
              </p>
            </div>
          </div>
          <button
            ref={closeButtonRef}
            onClick={onClose}
            className="p-1.5 rounded-full hover:bg-neutral-200/60 text-neutral-500 hover:text-neutral-900 transition-colors cursor-pointer"
            aria-label="Close accessibility settings"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Content Body */}
        <div className="p-6 space-y-6 overflow-y-auto max-h-[75vh]">
          {/* Section 1: Visual Contrast */}
          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <div>
                <span className="font-semibold text-xs text-neutral-900 block">
                  High Contrast Mode
                </span>
                <span className="text-[11px] text-neutral-500">
                  Ultra-crisp dark borders, max color contrast, and solid indicators for low-vision & albinism.
                </span>
              </div>
              <button
                type="button"
                onClick={toggleHighContrast}
                className={`relative inline-flex h-6 w-11 flex-shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors duration-200 ease-in-out focus:outline-none focus-visible:ring-2 focus-visible:ring-emerald-600 ${
                  highContrast ? 'bg-emerald-600' : 'bg-neutral-200'
                }`}
                role="switch"
                aria-checked={highContrast}
                aria-label="Toggle high contrast mode"
              >
                <span
                  className={`pointer-events-none inline-block h-5 w-5 transform rounded-full bg-white shadow-xs ring-0 transition duration-200 ease-in-out ${
                    highContrast ? 'translate-x-5' : 'translate-x-0'
                  }`}
                />
              </button>
            </div>
          </div>

          <hr className="border-neutral-100" />

          {/* Section 2: Text Size Scaling */}
          <div className="space-y-2.5">
            <div className="flex items-center justify-between">
              <div>
                <span className="font-semibold text-xs text-neutral-900 block">
                  Text Sizing (Magnification)
                </span>
                <span className="text-[11px] text-neutral-500">
                  Enlarge UI typography across all screens without horizontal scroll clipping.
                </span>
              </div>
              <Type className="w-4 h-4 text-neutral-400" />
            </div>

            <div className="grid grid-cols-3 gap-2 pt-1">
              {fontOptions.map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => setFontSize(opt.id)}
                  className={`px-3 py-2 rounded-xl text-xs font-semibold border flex flex-col items-center justify-center transition-all cursor-pointer ${
                    fontSize === opt.id
                      ? 'border-emerald-600 bg-emerald-50/70 text-emerald-900 ring-1 ring-emerald-600'
                      : 'border-neutral-200 bg-white hover:bg-neutral-50 text-neutral-700'
                  }`}
                >
                  <span>{opt.label}</span>
                  <span className="text-[10px] text-neutral-400 font-normal">{opt.desc}</span>
                </button>
              ))}
            </div>
          </div>

          <hr className="border-neutral-100" />

          {/* Section 3: Motion & Vestibular Safety */}
          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <div>
                <span className="font-semibold text-xs text-neutral-900 block">
                  Reduced Motion & No Spin
                </span>
                <span className="text-[11px] text-neutral-500">
                  Disables rotating gradient borders, glowing pulses, and transitions for vestibular safety.
                </span>
              </div>
              <button
                type="button"
                onClick={toggleReducedMotion}
                className={`relative inline-flex h-6 w-11 flex-shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors duration-200 ease-in-out focus:outline-none focus-visible:ring-2 focus-visible:ring-emerald-600 ${
                  reducedMotion ? 'bg-emerald-600' : 'bg-neutral-200'
                }`}
                role="switch"
                aria-checked={reducedMotion}
                aria-label="Toggle reduced motion"
              >
                <span
                  className={`pointer-events-none inline-block h-5 w-5 transform rounded-full bg-white shadow-xs ring-0 transition duration-200 ease-in-out ${
                    reducedMotion ? 'translate-x-5' : 'translate-x-0'
                  }`}
                />
              </button>
            </div>
          </div>

          <hr className="border-neutral-100" />

          {/* Section 4: Dyslexia-Friendly Font */}
          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <div>
                <span className="font-semibold text-xs text-neutral-900 block">
                  Dyslexia-Friendly Typography
                </span>
                <span className="text-[11px] text-neutral-500">
                  Increases character spacing, distinct letterforms, and baseline weight for readable reading.
                </span>
              </div>
              <button
                type="button"
                onClick={toggleDyslexicFont}
                className={`relative inline-flex h-6 w-11 flex-shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors duration-200 ease-in-out focus:outline-none focus-visible:ring-2 focus-visible:ring-emerald-600 ${
                  dyslexicFont ? 'bg-emerald-600' : 'bg-neutral-200'
                }`}
                role="switch"
                aria-checked={dyslexicFont}
                aria-label="Toggle dyslexia-friendly font"
              >
                <span
                  className={`pointer-events-none inline-block h-5 w-5 transform rounded-full bg-white shadow-xs ring-0 transition duration-200 ease-in-out ${
                    dyslexicFont ? 'translate-x-5' : 'translate-x-0'
                  }`}
                />
              </button>
            </div>
          </div>

          <hr className="border-neutral-100" />

          {/* Section 5: Plain Language Mode (Cognitive & Low-Literacy) */}
          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <div>
                <span className="font-semibold text-xs text-neutral-900 block">
                  Plain-Language Explanations
                </span>
                <span className="text-[11px] text-neutral-500">
                  Converts complex legal and cryptographic election jargon into simple, citizen-friendly summaries.
                </span>
              </div>
              <button
                type="button"
                onClick={togglePlainLanguage}
                className={`relative inline-flex h-6 w-11 flex-shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors duration-200 ease-in-out focus:outline-none focus-visible:ring-2 focus-visible:ring-emerald-600 ${
                  plainLanguage ? 'bg-emerald-600' : 'bg-neutral-200'
                }`}
                role="switch"
                aria-checked={plainLanguage}
                aria-label="Toggle plain-language explanations"
              >
                <span
                  className={`pointer-events-none inline-block h-5 w-5 transform rounded-full bg-white shadow-xs ring-0 transition duration-200 ease-in-out ${
                    plainLanguage ? 'translate-x-5' : 'translate-x-0'
                  }`}
                />
              </button>
            </div>
          </div>

          <hr className="border-neutral-100" />

          {/* Section 6: Audio Narration & Speech Synthesis */}
          <div className="space-y-2.5">
            <div className="flex items-center justify-between">
              <div>
                <span className="font-semibold text-xs text-neutral-900 block">
                  Audio Speech & Read-Aloud
                </span>
                <span className="text-[11px] text-neutral-500">
                  Hear fact-check verdicts read aloud for non-readers and visually impaired voters.
                </span>
              </div>
              <button
                type="button"
                onClick={handleTestSpeech}
                className={`px-3 py-1.5 rounded-xl text-xs font-semibold flex items-center gap-1.5 cursor-pointer transition-colors ${
                  isSpeaking
                    ? 'bg-rose-100 text-rose-800 border border-rose-300'
                    : 'bg-emerald-100 text-emerald-800 border border-emerald-300 hover:bg-emerald-200'
                }`}
              >
                {isSpeaking ? (
                  <>
                    <VolumeX className="w-3.5 h-3.5" />
                    <span>Stop Audio</span>
                  </>
                ) : (
                  <>
                    <Volume2 className="w-3.5 h-3.5" />
                    <span>Test Voice</span>
                  </>
                )}
              </button>
            </div>
          </div>
        </div>

        {/* Footer */}
        <div className="flex items-center justify-between px-6 py-3.5 border-t border-neutral-100 bg-neutral-50 text-xs">
          <button
            type="button"
            onClick={resetAccessibility}
            className="text-neutral-500 hover:text-neutral-800 flex items-center gap-1.5 font-medium cursor-pointer"
          >
            <RotateCcw className="w-3.5 h-3.5" />
            <span>Reset to Defaults</span>
          </button>

          <button
            type="button"
            onClick={onClose}
            className="px-4 py-1.5 bg-emerald-600 hover:bg-emerald-700 text-white rounded-xl font-semibold cursor-pointer shadow-xs"
          >
            Done
          </button>
        </div>
      </div>
    </div>
  );
};
