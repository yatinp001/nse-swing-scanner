import test from 'node:test';
import assert from 'node:assert/strict';
import { assessNewBuy } from './actionRules.js';

const position = { stop: 95, target2: 110 };
const candle = { date: '2026-11-24', eligible: true, score: 97, close: 101,
  low: 98, high: 105, ema20: 99, ema50: 96, macd: 2, macd_signal: 1 };

test('keeps a current weekly setup only when daily conditions still pass', () => {
  assert.equal(assessNewBuy(position, candle, candle.date).allowed, true);
  assert.equal(assessNewBuy(position, { ...candle, date: '2026-11-23' }, candle.date).allowed, false);
  assert.equal(assessNewBuy(position, null, candle.date).allowed, false);
});

test('withdraws a new buy after stop, target or daily reversal', () => {
  assert.equal(assessNewBuy(position, { ...candle, low: 94 }, candle.date).allowed, false);
  assert.equal(assessNewBuy(position, { ...candle, high: 111 }, candle.date).allowed, false);
  assert.equal(assessNewBuy(position, { ...candle, eligible: false }, candle.date).allowed, false);
  assert.equal(assessNewBuy(position, candle, candle.date, 95,
    { entry_zone_low: 98, entry_zone_high: 100 }).reason,
    'Latest close is outside the saved buy zone; do not chase');
  assert.equal(assessNewBuy(position, { ...candle, close: 96, low: 96, ema20: 99, ema50: 98,
    macd: -1, macd_signal: 0 }, candle.date).reason, 'Daily trend reversed');
});
