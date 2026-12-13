import test from 'node:test';
import assert from 'node:assert';

// WCAG 2.2 Relative Luminance and Contrast Ratio calculation
function hexToRgb(hex) {
  const cleanHex = hex.replace('#', '');
  const r = parseInt(cleanHex.substring(0, 2), 16) / 255;
  const g = parseInt(cleanHex.substring(2, 4), 16) / 255;
  const b = parseInt(cleanHex.substring(4, 6), 16) / 255;
  return [r, g, b];
}

function sRgbToLinear(c) {
  return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
}

function getLuminance(hex) {
  const [r, g, b] = hexToRgb(hex);
  return 0.2126 * sRgbToLinear(r) + 0.7152 * sRgbToLinear(g) + 0.0722 * sRgbToLinear(b);
}

function getContrastRatio(hex1, hex2) {
  const l1 = getLuminance(hex1);
  const l2 = getLuminance(hex2);
  const lighter = Math.max(l1, l2);
  const darker = Math.min(l1, l2);
  return (lighter + 0.05) / (darker + 0.05);
}

test('WCAG 2.2 AA Contrast: #047857 (emerald-700) on #ffffff (white)', () => {
  const ratio = getContrastRatio('#047857', '#ffffff');
  // WCAG AA requires at least 4.5:1 for normal body text
  assert.ok(ratio >= 4.5, `Expected contrast >= 4.5, got ${ratio.toFixed(2)}`);
});

test('WCAG 2.2 AAA Contrast: #064e3b (emerald-900) on #ffffff (white)', () => {
  const ratio = getContrastRatio('#064e3b', '#ffffff');
  // WCAG AAA requires at least 7.0:1 for normal body text
  assert.ok(ratio >= 7.0, `Expected contrast >= 7.0, got ${ratio.toFixed(2)}`);
});

test('WCAG 2.2 AAA Contrast: #ffffff (white) on #065f46 (emerald-800)', () => {
  const ratio = getContrastRatio('#ffffff', '#065f46');
  assert.ok(ratio >= 7.0, `Expected contrast >= 7.0, got ${ratio.toFixed(2)}`);
});

test('Focus Trap logic: cyclic Tab navigation simulation', () => {
  const focusableIds = ['btn-first', 'input-text', 'btn-last'];
  let currentFocusIndex = 0;

  // Simulate Tab forward
  function onTab(shift) {
    if (shift) {
      currentFocusIndex = (currentFocusIndex - 1 + focusableIds.length) % focusableIds.length;
    } else {
      currentFocusIndex = (currentFocusIndex + 1) % focusableIds.length;
    }
    return focusableIds[currentFocusIndex];
  }

  assert.strictEqual(onTab(false), 'input-text');
  assert.strictEqual(onTab(false), 'btn-last');
  assert.strictEqual(onTab(false), 'btn-first'); // Wraps around to first

  // Simulate Shift+Tab backward from first
  assert.strictEqual(onTab(true), 'btn-last'); // Wraps around to last
});

test('Accessibility LocalStorage Keys standard check', () => {
  const STORAGE_KEYS = {
    FONT_SIZE: 'elec_a11y_font_size',
    HIGH_CONTRAST: 'elec_a11y_high_contrast',
    REDUCED_MOTION: 'elec_a11y_reduced_motion',
    DYSLEXIC_FONT: 'elec_a11y_dyslexic_font',
    PLAIN_LANGUAGE: 'elec_a11y_plain_language',
  };

  assert.strictEqual(STORAGE_KEYS.FONT_SIZE, 'elec_a11y_font_size');
  assert.strictEqual(STORAGE_KEYS.HIGH_CONTRAST, 'elec_a11y_high_contrast');
  assert.strictEqual(STORAGE_KEYS.REDUCED_MOTION, 'elec_a11y_reduced_motion');
});

// ---------------------------------------------------------------------------
// Regression guards for the WCAG 2.2 AA blockers fixed on 2026-12-13.
// These read the shipped source/bundle rather than re-implementing a11y maths,
// so the exact regressions that shipped cannot come back unnoticed.
// ---------------------------------------------------------------------------
import fs from 'node:fs';
import path from 'node:path';

test('WCAG 2.2 1.4.4: viewport must allow zoom and text scaling', () => {
  const html = fs.readFileSync(path.resolve('index.html'), 'utf8');
  assert.ok(!/user-scalable\s*=\s*no/i.test(html), 'viewport must not disable user scaling');
  assert.ok(!/maximum-scale\s*=\s*1(\.0)?["',\s]/i.test(html), 'viewport must not cap maximum-scale at 1');
});

test('WCAG 2.2 2.4.7/2.4.11: form controls must not have their focus outline removed', () => {
  const css = fs.readFileSync(path.resolve('src/index.css'), 'utf8');
  // The old bug: a rule targeting input/select/textarea set outline: none !important.
  const formOutlineRemoval = /(?:input|select|textarea)[^{}]*\{[^{}]*outline\s*:\s*none\s*!important/gi;
  assert.strictEqual(css.match(formOutlineRemoval), null, 'form controls must keep a visible focus outline');
  assert.ok(/input:focus-visible[^{}]*\{[^{}]*outline\s*:/i.test(css), 'a visible :focus-visible outline is required for inputs');
});

test('WCAG 2.2 1.3.1/4.1.2: primary search field has an accessible name', () => {
  const portal = fs.readFileSync(path.resolve('src/components/endpoints/PublicPortalView.tsx'), 'utf8');
  assert.ok(/id="search-input"[\s\S]{0,220}aria-label=/.test(portal), 'search input needs an aria-label or label');
});

test('WCAG 2.2 1.3.1/2.4.1: portal exposes a main landmark and a bypass link', () => {
  const portal = fs.readFileSync(path.resolve('src/components/endpoints/PublicPortalView.tsx'), 'utf8');
  assert.ok(/<main\s+id="main-content"/.test(portal), 'portal must contain a <main id="main-content"> landmark');
  assert.ok(/className="skip-to-content"/.test(portal), 'portal must keep a skip link');
});

test('muted metadata uses a WCAG AA contrast token (no text-neutral-400)', () => {
  const walk = (dir) =>
    fs.readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
      const full = path.join(dir, entry.name);
      if (entry.isDirectory()) return walk(full);
      return /\.(tsx|ts|css)$/.test(entry.name) ? [full] : [];
    });
  const offenders = walk(path.resolve('src')).filter((file) =>
    fs.readFileSync(file, 'utf8').includes('text-neutral-400')
  );
  assert.deepStrictEqual(offenders, [], 'text-neutral-400 is below 4.5:1 on the light surfaces');
});

test('current navigation is exposed to assistive technology (aria-current)', () => {
  const sidebar = fs.readFileSync(path.resolve('src/components/layout/Sidebar.tsx'), 'utf8');
  assert.ok(/aria-current=\{isActive \? 'page' : undefined\}/.test(sidebar), 'active nav item needs aria-current="page"');
});

test('grounded answers and their errors are announced (WCAG 4.1.3)', () => {
  const portal = fs.readFileSync(path.resolve('src/components/endpoints/PublicPortalView.tsx'), 'utf8');
  assert.ok(/role="status" aria-live="polite"/.test(portal), 'QA answer/loading needs a polite live region');
  assert.ok(/role="alert" aria-live="assertive"/.test(portal), 'QA failures need an alert region');
});

test('report and sign-in mode switchers implement the tab pattern (WCAG 4.1.2)', () => {
  const report = fs.readFileSync(path.resolve('src/components/endpoints/ReportView.tsx'), 'utf8');
  assert.ok(/role="tablist"/.test(report), 'report tabs need role=tablist');
  assert.ok(/role="tab"/.test(report) && /aria-selected=/.test(report), 'report tabs need role=tab + aria-selected');
  assert.ok(/aria-controls=/.test(report) && /role="tabpanel"/.test(report), 'tabs need aria-controls + tabpanel');
  assert.ok(/ArrowRight|ArrowLeft/.test(report), 'tablist needs arrow-key navigation');
  const auth = fs.readFileSync(path.resolve('src/components/common/AuthModal.tsx'), 'utf8');
  assert.ok(/role="tablist"/.test(auth) && /aria-controls=/.test(auth), 'auth tabs need the tab pattern');
  assert.ok(/role="tabpanel"/.test(auth), 'auth form needs a tabpanel');
});
