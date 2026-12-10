// Reference levels are from the saved scan. The caller supplies a current broker quote.
export function assessEntryPrice(stock, priceInput) {
  if (priceInput == null || String(priceInput).trim() === '') return null;
  const price = Number(priceInput);
  const entry = Number(stock?.close);
  const stop = Number(stock?.stop);
  const target1 = Number(stock?.target_1r);
  const target2 = Number(stock?.target_2r);
  const zoneHigh = Number(stock?.entry_zone_high);
  if (![price, entry, stop, target1, target2, zoneHigh].every(Number.isFinite) ||
      price <= 0 || entry <= stop || target2 <= entry) return null;
  const originalRisk = entry - stop;
  const moveR = (price - entry) / originalRisk;
  const currentRisk = price - stop;
  const remainingReward = target2 - price;
  return {
    moveR,
    remainingRewardRisk: currentRisk > 0 ? Math.max(0, remainingReward) / currentRisk : null,
    aboveZone: price > zoneHigh,
    reachedOneR: price >= target1,
    reachedTwoR: price >= target2,
    belowStop: price <= stop,
  };
}
