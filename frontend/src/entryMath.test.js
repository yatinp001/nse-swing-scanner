import test from 'node:test';
import assert from 'node:assert/strict';
import { assessEntryPrice } from './entryMath.js';

const choicein = { close: 770.45, stop: 761.4, target_1r: 779.5,
  target_2r: 788.55, entry_zone_high: 770.45 };

test('shows a reached 1R level and the reduced reward when entering late', () => {
  const result = assessEntryPrice(choicein, '780.10');
  assert.equal(result.reachedOneR, true);
  assert.equal(result.reachedTwoR, false);
  assert.equal(result.aboveZone, true);
  assert.equal(result.moveR.toFixed(2), '1.07');
  assert.equal(result.remainingRewardRisk.toFixed(2), '0.45');
});

test('requires a valid entered price and valid saved plan levels', () => {
  assert.equal(assessEntryPrice(choicein, ''), null);
  assert.equal(assessEntryPrice(choicein, '-1'), null);
  assert.equal(assessEntryPrice({ ...choicein, stop: 780 }, '781'), null);
});
