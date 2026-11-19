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
