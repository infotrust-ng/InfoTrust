import React from 'react';
import { useAccessibility } from '../../context/AccessibilityContext';
import { termsIn } from '../../lib/plainLanguage';

/**
 * Explains the election words in a text that must not be reworded (an answer, or a
 * finding approved by a reviewer). Shows nothing when technical wording is on.
 */
export const WordsExplained: React.FC<{ text: string }> = ({ text }) => {
  const { plainLanguage } = useAccessibility();
  const terms = plainLanguage ? termsIn(text) : [];
  if (terms.length === 0) return null;
  return (
    <section
      aria-label="What these words mean"
      data-testid="words-explained"
      className="rounded-xl border border-neutral-200 bg-neutral-50 p-3 text-xs sm:text-sm text-neutral-800"
    >
      <p className="font-semibold text-neutral-900">What these words mean</p>
      <dl className="mt-1.5 space-y-1">
        {terms.map(({ term, meaning }) => (
          <div key={term}>
            <dt className="inline font-semibold">{term}: </dt>
            <dd className="inline">{meaning}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
};
