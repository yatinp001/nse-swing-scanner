import test from 'node:test';
import assert from 'node:assert/strict';
import { planBasket } from './basketMath.js';

const stocks = Array.from({ length: 6 }, (_, index) => ({
  symbol: `S${index}`, eligible: true, score: index === 5 ? 94 : 99 - index,
  close: 100, stop: 95, target_2r: 110,
}));

test('selects no more than five 95+ eligible stocks', () => {
  const plan = planBasket(stocks, { capital: 30000, allocationPct: 20, riskPct: 1, maxPositions: 5 });
  assert.equal(plan.positions.length, 5);
  assert.ok(plan.positions.every(row => row.score >= 95));
  assert.ok(plan.positions.every(row => row.investment <= 6000));
  assert.ok(plan.totalRisk <= 1500);
});

test('three targets and two stops can be profitable after estimated costs', () => {
  const plan = planBasket(stocks, { capital: 30000, allocationPct: 20, riskPct: 1, maxPositions: 5 });
  assert.ok(plan.worstThreeWin > 0);
  assert.ok(plan.positions.every(row => row.breakeven > row.close));
  assert.ok(plan.positions.every(row => row.netRiskReward < 2));
});

test('does not fabricate a five-stock scenario when fewer qualify', () => {
  const plan = planBasket(stocks.slice(0, 2), { capital: 30000, allocationPct: 20, riskPct: 1, maxPositions: 5 });
  assert.equal(plan.worstThreeWin, null);
});

test('rejects a basket allocation above available capital', () => {
  const plan = planBasket(stocks, { capital: 30000, allocationPct: 30, riskPct: 1, maxPositions: 5 });
  assert.equal(plan.valid, false);
  assert.equal(plan.positions.length, 0);
});

test('zero-share candidates do not count as executable wins', () => {
  const plan = planBasket(stocks, { capital: 100, allocationPct: 20, riskPct: 1, maxPositions: 5 });
  assert.equal(plan.executableCount, 0);
  assert.equal(plan.worstThreeWin, null);
});

test('fills available slots with the next affordable 95+ stock', () => {
  const list = [{ ...stocks[0], close: 10000, stop: 9500, target_2r: 11000 },
    ...stocks.slice(1, 5), { ...stocks[5], score: 95 }];
  const plan = planBasket(list, { capital: 30000, allocationPct: 20, riskPct: 1, maxPositions: 5 });
  assert.equal(plan.candidates.length, 6);
  assert.equal(plan.executableCount, 5);
  assert.ok(plan.positions.every(row => row.symbol !== 'S0'));
});
