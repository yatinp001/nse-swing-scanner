"""Review saved scan levels against later completed daily candles, without assuming a trade."""

from __future__ import annotations


def review_levels(stop, target1, target2, candles: list[dict], max_sessions: int = 5) -> dict:
    result = {"status": "PENDING", "hit_1r": False, "hit_2r": False,
              "hit_stop": False, "hit_1r_date": None, "hit_2r_date": None,
              "hit_stop_date": None, "ambiguous_date": None,
              "observed_sessions": min(len(candles), max_sessions), "max_sessions": max_sessions}
    if (stop is None or target1 is None or target2 is None or
            not 0 < float(stop) < float(target1) < float(target2)):
        result["status"] = "LEVELS_UNAVAILABLE"
        return result
    stop, target1, target2 = float(stop), float(target1), float(target2)
    for candle in candles[:max_sessions]:
        day = candle["trading_date"]
        opened, high, low = (float(candle[key]) for key in ("open", "high", "low"))
        # The opening print establishes sequence before the day's high/low.
        if opened <= stop:
            result.update(status="STOP_AFTER_1R" if result["hit_1r"] else "STOP_FIRST",
                          hit_stop=True, hit_stop_date=day)
            return result
        if opened >= target2:
            result.update(status="TARGET_2R", hit_1r=True, hit_2r=True,
                          hit_1r_date=result["hit_1r_date"] or day, hit_2r_date=day)
            return result
        if opened >= target1 and not result["hit_1r"]:
            result.update(hit_1r=True, hit_1r_date=day)
        # Daily OHLC cannot establish which intraday extreme occurred first.
        if low <= stop and high >= target2:
            result.update(status="AMBIGUOUS_SAME_CANDLE", ambiguous_date=day)
            return result
        if low <= stop and high >= target1 and not result["hit_1r"]:
            result.update(status="AMBIGUOUS_SAME_CANDLE", ambiguous_date=day)
            return result
        if low <= stop:
            result.update(status="STOP_AFTER_1R" if result["hit_1r"] else "STOP_FIRST",
                          hit_stop=True, hit_stop_date=day)
            return result
        if high >= target2:
            result.update(status="TARGET_2R", hit_1r=True, hit_2r=True,
                          hit_1r_date=result["hit_1r_date"] or day, hit_2r_date=day)
            return result
        if high >= target1 and not result["hit_1r"]:
            result.update(hit_1r=True, hit_1r_date=day)
    result["status"] = ("TARGET_1R_ONLY" if result["hit_1r"] else "NO_LEVEL_HIT") if len(candles) >= max_sessions else (
        "TARGET_1R_PENDING" if result["hit_1r"] else "PENDING")
    return result
