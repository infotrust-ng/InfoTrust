import React from 'react';
import { useAccessibility } from '../../context/AccessibilityContext';
import { termsIn } from '../../lib/plainLanguage';

/**
 * Explains the election words in a text that must not be reworded (an answer, or a
 * finding approved by a reviewer). Shows nothing when technical wording is on.
 *
 * The explanations exist in English only. Beside a translated answer, whose `title` is in
 * the language `lang`, they are marked as English.
 */
export const WordsExplained: React.FC<{ text: string; title?: string; lang?: string }> = ({ text, title, lang }) => {
  const { plainLanguage } = useAccessibility();
  const terms = plainLanguage ? termsIn(text) : [];
  if (terms.length === 0) return null;
  return (
    <section
      aria-label={title ?? 'What these words mean'}
      lang={lang}
      data-testid="words-explained"
      className="rounded-xl border border-neutral-200 bg-neutral-50 p-3 text-xs sm:text-sm text-neutral-800"
    >
      <p className="font-semibold text-neutral-900">
        {title ?? 'What these words mean'}
        {title && <span lang="en" className="font-normal text-neutral-600"> (English)</span>}
      </p>
      <dl lang={lang && 'en'} className="mt-1.5 space-y-1">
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
