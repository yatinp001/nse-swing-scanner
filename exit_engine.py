"""Explain daily end-of-day actions for recorded open delivery positions."""

from __future__ import annotations


def review_position(trade: dict, candle: dict | None, scan_date: str,
                    holding_sessions: int) -> dict:
    """Return a rule-based review; never pretend that an order was executed."""
    close = candle.get("close") if candle else None
    score = candle.get("score") if candle else None

    def result(action: str, reason: str) -> dict:
        return {"action": action, "reason": reason, "reference_close": close,
                "score": score, "trading_date": scan_date}

    stop, target = trade.get("stop_price"), trade.get("target_price")
    if stop is None or target is None or not (0 < float(stop) < float(target)):
        return result("PLAN_MISSING", "Add a stop-loss and target to monitor this holding")
    if scan_date <= trade["entry_date"]:
        return result("DATA_PENDING", "Waiting for the first completed session after your entry")
    if not candle or close is None:
        return result("DATA_PENDING", "This stock has no verified candle in the latest scan")
    stop, target = float(stop), float(target)
    low, high = candle.get("low"), candle.get("high")
    if low is not None and high is not None and float(low) <= stop and float(high) >= target:
        return result("CHECK_EXECUTION", "Stop and target both touched in one daily candle; check broker order history")
    if (low is not None and float(low) <= stop) or float(close) <= stop:
        return result("EXIT_ALERT", "Stop-loss level reached; check whether your sell order executed")
    if (high is not None and float(high) >= target) or float(close) >= target:
        return result("EXIT_ALERT", "Target level reached; check whether your sell order executed")
    ema20, ema50 = candle.get("ema20"), candle.get("ema50")
    macd, signal = candle.get("macd"), candle.get("macd_signal")
    if all(value is not None for value in (ema20, ema50, macd, signal)) and \
            float(close) < float(ema20) and float(close) < float(ema50) and float(macd) < float(signal):
        return result("EXIT_ALERT", "Trend reversed below both moving averages with bearish momentum")
    if holding_sessions >= 5:
        return result("EXIT_ALERT", "Five completed sessions have passed since entry; review the planned time exit")
    return result("HOLD", "Stop, target and reversal exit rules have not triggered on this completed session")
