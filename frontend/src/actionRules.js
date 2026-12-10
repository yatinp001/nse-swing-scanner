// A weekly plan is a snapshot. A fresh daily scan may invalidate a new entry.
export function assessNewBuy(position, latest, scanDate, minimumScore = 95, buyZone = null) {
  if (!latest || latest.date !== scanDate) return { allowed: false, reason: 'Latest stock candle unavailable' };
  if (!latest.eligible || Number(latest.score) < minimumScore)
    return { allowed: false, reason: 'Daily buy conditions no longer pass' };
  const close = Number(latest.close);
  const stop = Number(position.stop);
  const target = Number(position.target2);
  const low = Number(latest.low), high = Number(latest.high);
  if ([latest.close, latest.low, latest.high, position.stop, position.target2].some(value => value == null) ||
      ![close, low, high, stop, target].every(Number.isFinite))
    return { allowed: false, reason: 'Price or plan level unavailable' };
  if (close <= stop || low <= stop)
    return { allowed: false, reason: 'Saved stop-loss level was reached' };
  if (close >= target || high >= target)
    return { allowed: false, reason: 'Saved target was already reached; do not chase' };
  if (buyZone && Number.isFinite(Number(buyZone.entry_zone_low)) &&
      Number.isFinite(Number(buyZone.entry_zone_high)) &&
      (close < Number(buyZone.entry_zone_low) || close > Number(buyZone.entry_zone_high)))
    return { allowed: false, reason: 'Latest close is outside the saved buy zone; do not chase' };
  const ema20 = Number(latest.ema20), ema50 = Number(latest.ema50);
  const macd = Number(latest.macd), signal = Number(latest.macd_signal);
  if ([latest.ema20, latest.ema50, latest.macd, latest.macd_signal].some(value => value == null) ||
      ![ema20, ema50, macd, signal].every(Number.isFinite))
    return { allowed: false, reason: 'Daily technical confirmation unavailable' };
  if (close < ema20 && close < ema50 && macd < signal)
    return { allowed: false, reason: 'Daily trend reversed' };
  return { allowed: true, reason: 'Daily setup still passes' };
}
