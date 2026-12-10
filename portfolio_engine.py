"""Point-in-time portfolio research; never converts a score into a win probability."""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class PortfolioConfig:
    capital: float = 30_000
    max_portfolio_risk_pct: float = 1.0
    max_positions: int = 5
    max_stock_allocation_pct: float = 20.0
    max_sector_exposure_pct: float = 40.0
    max_sector_positions: int = 2
    max_correlation: float = .80
    minimum_score: float = 95.0
    maximum_atr_pct: float = 6.0
    minimum_samples: int = 30
    charges_bps: float = 15.0
    slippage_bps: float = 10.0

    def validate(self) -> None:
        if self.capital <= 0 or not 1 <= self.max_positions <= 10 or not 0 < self.max_portfolio_risk_pct <= 5:
            raise ValueError("Invalid capital, position count or portfolio risk")
        if not 0 < self.max_stock_allocation_pct <= 100 or not 0 < self.max_sector_exposure_pct <= 100:
            raise ValueError("Invalid allocation limits")
        if not 1 <= self.max_sector_positions <= 10:
            raise ValueError("Invalid sector position limit")
        if not 0 <= self.max_correlation <= 1 or not 0 <= self.minimum_score <= 100:
            raise ValueError("Invalid correlation or score threshold")


def wilson_interval(successes: int, sample: int, z: float = 1.96) -> tuple[float, float] | None:
    if sample <= 0:
        return None
    p = successes / sample
    d = 1 + z * z / sample
    center = (p + z * z / (2 * sample)) / d
    half = z * math.sqrt(p * (1 - p) / sample + z * z / (4 * sample * sample)) / d
    return round(max(0, center - half) * 100, 2), round(min(1, center + half) * 100, 2)


def trailing_outcomes(history: pd.DataFrame, as_of: str, minimum_samples: int = 30) -> dict:
    """Non-overlapping historical 5-session windows ending no later than as_of."""
    frame = history.loc[:as_of].sort_index()
    if len(frame) < 160:
        return {"status": "INSUFFICIENT HISTORICAL DATA", "sample_size": 0}
    close, high, low = (frame[column].astype(float).to_numpy() for column in ("Close", "High", "Low"))
    # Window i uses only i..i+5, never any candle after the selection timestamp.
    windows = []
    for i in range(0, len(frame) - 5, 5):
        start = close[i]
        if start <= 0:
            continue
        windows.append({"return_3d_pct": (close[i + 3] / start - 1) * 100,
                        "return_5d_pct": (close[i + 5] / start - 1) * 100,
                        "mfe_pct": (max(high[i + 1:i + 6]) / start - 1) * 100,
                        "mae_pct": (min(low[i + 1:i + 6]) / start - 1) * 100})
    if len(windows) < minimum_samples:
        return {"status": "INSUFFICIENT HISTORICAL DATA", "sample_size": len(windows)}
    values = pd.DataFrame(windows)
    close_series = frame["Close"].astype(float)
    true_range = pd.concat([(frame["High"] - frame["Low"]).abs(),
        (frame["High"] - close_series.shift()).abs(),
        (frame["Low"] - close_series.shift()).abs()], axis=1).max(axis=1)
    atr14 = float(true_range.rolling(14).mean().iloc[-1])
    daily_returns = close_series.pct_change().dropna().tail(60)
    positive3 = int((values["return_3d_pct"] > 0).sum())
    positive5 = int((values["return_5d_pct"] > 0).sum())
    return {"status": "sufficient", "sample_size": len(values),
        "positive_3d_pct": round(positive3 / len(values) * 100, 2),
        "positive_5d_pct": round(positive5 / len(values) * 100, 2),
        "positive_3d_ci95": wilson_interval(positive3, len(values)),
        "positive_5d_ci95": wilson_interval(positive5, len(values)),
        "average_3d_pct": round(float(values["return_3d_pct"].mean()), 2),
        "average_5d_pct": round(float(values["return_5d_pct"].mean()), 2),
        "median_3d_pct": round(float(values["return_3d_pct"].median()), 2),
        "median_5d_pct": round(float(values["return_5d_pct"].median()), 2),
        "average_mfe_pct": round(float(values["mfe_pct"].mean()), 2),
        "average_mae_pct": round(float(values["mae_pct"].mean()), 2),
        "atr14": round(atr14, 2),
        "atr_pct": round(atr14 / close[-1] * 100, 2),
        "volatility_5d_pct": round(float(daily_returns.std() * math.sqrt(5) * 100), 2),
        "average_downside_5d_pct": round(float(values["return_5d_pct"].clip(upper=0).mean()), 2),
        "method": "Non-overlapping trailing 5-session windows; unconditional stock history, not score-conditioned signals"}


def market_regime(market: dict | None) -> dict:
    if not market or market.get("breadth", {}).get("coverage_pct", 0) < 90:
        return {"name": "Unavailable", "reason": "Market data coverage below 90%"}
    indices = market.get("indices") or {}
    selected = [indices.get(name) for name in ("Nifty 50", "Bank Nifty", "Nifty Midcap 50")]
    if any(index is None for index in selected):
        return {"name": "Unavailable", "reason": "One or more index candles unavailable"}
    bullish = sum(index["trend"] == "Bullish" for index in selected)
    bearish = sum(index["trend"] == "Bearish" for index in selected)
    advances = market["breadth"].get("advance_pct")
    if advances is None:
        return {"name": "Unavailable", "reason": "Market breadth unavailable"}
    if bearish == 3 and advances < 40:
        name = "Strong Bearish"
    elif bearish >= 2 and advances < 50:
        name = "Bearish"
    elif bullish == 3 and advances >= 60:
        name = "Strong Bullish"
    elif bullish >= 2 and advances >= 50:
        name = "Bullish"
    else:
        name = "Neutral"
    return {"name": name, "bullish_indices": bullish, "bearish_indices": bearish,
            "advance_pct": advances,
            "method": "Three index EMA20/5-session trend votes plus Nifty 500 advance percentage"}


def _correlation(a: pd.DataFrame, b: pd.DataFrame, as_of: str) -> float | None:
    aligned = pd.concat([a.loc[:as_of, "Close"].pct_change(),
                         b.loc[:as_of, "Close"].pct_change()], axis=1, join="inner").dropna().tail(60)
    if len(aligned) < 30:
        return None
    value = float(aligned.iloc[:, 0].corr(aligned.iloc[:, 1]))
    return value if np.isfinite(value) else None


def _position(row: dict, stats: dict, config: PortfolioConfig) -> dict | None:
    entry, stop = float(row["close"]), float(row["stop"])
    if entry <= stop or stop <= 0:
        return None
    s, c = config.slippage_bps / 10_000, config.charges_bps / 10_000
    buy = entry * (1 + s)
    sell_stop = stop * (1 - s)
    net_loss_per_share = buy - sell_stop + (buy + sell_stop) * c
    risk_budget = config.capital * config.max_portfolio_risk_pct / 100 / config.max_positions
    quantity = min(math.floor(risk_budget / net_loss_per_share),
                   math.floor(config.capital * config.max_stock_allocation_pct / 100 / (buy * (1 + c))))
    if quantity < 1:
        return None
    # Raise the raw 2R level just enough to clear 2R after expected round-trip costs.
    required_target = (buy * (1 + c) + 2 * net_loss_per_share) / ((1 - s) * (1 - c))
    target = max(float(row["target_2r"]), required_target)
    if target > float(row["target_2r"]) * 1.03:
        return None
    sell_target = target * (1 - s)
    net_profit_per_share = sell_target - buy - (buy + sell_target) * c
    net_rr = net_profit_per_share / net_loss_per_share
    if net_rr < 2 - 1e-9:
        return None
    investment = quantity * buy * (1 + c)
    expected_net_pct = stats["average_5d_pct"] - 2 * (config.charges_bps + config.slippage_bps) / 100
    downside_pct = abs(stats["average_downside_5d_pct"])
    return {"symbol": row["symbol"], "score": float(row["score"]),
        "sector": row.get("industry") or "Unclassified", "entry": entry, "stop": stop,
        "target1": float(row["target_1r"]), "target2": target,
        "quantity": quantity, "investment": round(investment, 2),
        "weight_pct": round(investment / config.capital * 100, 2),
        "planned_risk": round(quantity * net_loss_per_share, 2), "net_rr": round(net_rr, 2),
        "expected_return_pct": round(expected_net_pct, 2),
        "expected_downside_pct": round(downside_pct, 2), "stats": stats}


def select_portfolio(ranked: pd.DataFrame, histories: dict[str, pd.DataFrame],
                     market: dict | None, config: PortfolioConfig = PortfolioConfig(),
                     validated: bool = False) -> dict:
    config.validate()
    regime = market_regime(market)
    result = {"classification": "NO TRADE", "market_regime": regime,
              "positions": [], "rejections": {}, "capital": config.capital,
              "planned_risk": 0, "allocated_capital": 0, "expected_return_pct": None,
              "expected_downside_pct": None, "validated": validated,
              "method": "Beam search over eligible candidates; expected net return minus downside, volatility and correlation penalties"}
    if ranked.empty or regime["name"] in ("Unavailable", "Bearish", "Strong Bearish"):
        result["reason"] = "Insufficient verified market data, bearish regime, or no scored stocks"
        return result
    if regime["name"] == "Neutral":
        config = replace(config, max_positions=min(config.max_positions, 3),
                         max_portfolio_risk_pct=config.max_portfolio_risk_pct * .5)
        result["exposure_adjustment"] = "Neutral market: half risk budget and at most three stocks"
    date = str(ranked.iloc[0]["date"])
    candidates = []
    for row in ranked.to_dict(orient="records"):
        symbol = row["symbol"]
        if not row.get("eligible"):
            continue
        if float(row.get("score", 0)) < config.minimum_score:
            result["rejections"][symbol] = f"Score below portfolio minimum {config.minimum_score:g}"
            continue
        history = histories.get(symbol)
        if history is None:
            result["rejections"][symbol] = "Missing OHLCV history"
            continue
        stats = trailing_outcomes(history, date, config.minimum_samples)
        if stats["status"] != "sufficient":
            result["rejections"][symbol] = "Insufficient historical sample"
            continue
        if stats["atr_pct"] > config.maximum_atr_pct:
            result["rejections"][symbol] = "Excessive ATR volatility"
            continue
        position = _position(row, stats, config)
        if not position:
            result["rejections"][symbol] = "Capital, risk, or net 1:2 constraint"
            continue
        if position["expected_return_pct"] <= 0:
            result["rejections"][symbol] = "Trailing expected net return non-positive"
            continue
        candidates.append(position)
    candidates.sort(key=lambda item: (-item["expected_return_pct"] + item["expected_downside_pct"] * .5,
                                      -item["score"], item["symbol"]))
    candidates = candidates[:25]
    if not candidates:
        result["reason"] = "No stock passed individual history, risk, cost and volatility filters"
        return result
    # Beam search compares combinations, not merely individual score order.
    beam: list[tuple[float, list[dict]]] = [(0.0, [])]
    for candidate in candidates:
        options = list(beam)
        for _, selected in beam:
            if len(selected) >= config.max_positions:
                continue
            if sum(item["investment"] for item in selected) + candidate["investment"] > config.capital:
                continue
            sector_pct = sum(item["weight_pct"] for item in selected if item["sector"] == candidate["sector"])
            sector_count = sum(item["sector"] == candidate["sector"] for item in selected)
            if sector_pct + candidate["weight_pct"] > config.max_sector_exposure_pct or sector_count >= config.max_sector_positions:
                continue
            correlations = [_correlation(histories[item["symbol"]], histories[candidate["symbol"]], date)
                            for item in selected]
            if any(value is None or abs(value) > config.max_correlation for value in correlations):
                continue
            group = selected + [candidate]
            expected = sum(item["weight_pct"] * item["expected_return_pct"] / 100 for item in group)
            downside = sum(item["weight_pct"] * item["expected_downside_pct"] / 100 for item in group)
            volatility = sum(item["weight_pct"] * item["stats"]["volatility_5d_pct"] / 100 for item in group)
            corr_penalty = sum(abs(value) for value in correlations) * .1
            objective = expected - .5 * downside - .1 * volatility - corr_penalty
            options.append((objective, group))
        options.sort(key=lambda pair: (-pair[0], -len(pair[1]), tuple(item["symbol"] for item in pair[1])))
        beam = options[:100]
    best_score, selected = beam[0]
    if not selected or best_score <= 0:
        result["reason"] = "No combination has positive risk-adjusted trailing objective"
        return result
    result["positions"] = [{**item, "rank": index + 1} for index, item in enumerate(selected)]
    result["planned_risk"] = round(sum(item["planned_risk"] for item in selected), 2)
    result["allocated_capital"] = round(sum(item["investment"] for item in selected), 2)
    result["expected_return_pct"] = round(sum(item["weight_pct"] * item["expected_return_pct"] / 100 for item in selected), 2)
    result["expected_downside_pct"] = round(sum(item["weight_pct"] * item["expected_downside_pct"] / 100 for item in selected), 2)
    result["classification"] = ("STRONG PORTFOLIO SETUP" if validated and regime["name"] == "Strong Bullish"
                                and len(selected) >= 5 else "MODERATE PORTFOLIO SETUP" if validated
                                else "WEAK PORTFOLIO SETUP")
    result["reason"] = ("Research candidate; out-of-sample portfolio validation is not positive"
                        if not validated else "Validated historical conditions passed; future profit is still uncertain")
    result["objective"] = round(best_score, 3)
    return result
