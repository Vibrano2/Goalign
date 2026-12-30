import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  DISPLAY_CURRENCIES,
  formatFiat,
  fxLabel,
  isDisplayCurrency,
} from './fiat.js';

const RATES = { NGN: 1550, EUR: 0.92, GBP: 0.79 };

test('display currencies match the fx contract set', () => {
  // USA-first: USD default first, NGN last.
  assert.deepEqual(DISPLAY_CURRENCIES, [
    'USD',
    'EUR',
    'GBP',
    'AED',
    'ZAR',
    'KES',
    'GHS',
    'NGN',
  ]);
  assert.equal(isDisplayCurrency('NGN'), true);
  assert.equal(isDisplayCurrency('JPY'), false);
});

test('formatFiat converts with the reference rate', () => {
  assert.equal(formatFiat(100, 'NGN', RATES), '₦155,000.00');
  assert.equal(formatFiat(100, 'EUR', RATES), '€92.00');
  assert.equal(formatFiat(100, 'USD', RATES), '$100.00');
  assert.equal(formatFiat(0, 'NGN', RATES), '₦0.00');
});

test('formatFiat keeps small coin prices readable', () => {
  assert.equal(formatFiat(0.0001, 'NGN', RATES), '₦0.155');
});

test('formatFiat returns null instead of inventing a figure', () => {
  assert.equal(formatFiat(100, 'GHS', RATES), null);
  assert.equal(formatFiat(100, 'NGN', null), null);
  assert.equal(formatFiat(null, 'NGN', RATES), null);
  assert.equal(formatFiat('not-a-number', 'NGN', RATES), null);
  assert.equal(formatFiat(100, 'JPY', RATES), null);
});

test('fxLabel names the source, date and stale state', () => {
  assert.equal(
    fxLabel({ date: '2026-12-30', stale: false }),
    'Reference rate, Dec 30, 2026, Frankfurter (central bank)'
  );
  assert.equal(
    fxLabel({ date: '2026-12-29', stale: true }),
    'Reference rate, Dec 29, 2026, Frankfurter (central bank), may be out of date'
  );
  assert.equal(fxLabel(null), 'Reference rate, Frankfurter (central bank)');
});
