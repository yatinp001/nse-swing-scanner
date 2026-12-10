"""End-of-day market breadth and equal-weight industry strength proxies."""

from __future__ import annotations

import logging

import pandas as pd
import yfinance as yf


LOG = logging.getLogger(__name__)
INDEX_SYMBOLS = {"Nifty 50": "^NSEI", "Bank Nifty": "^NSEBANK",
                 "Nifty Midcap 50": "^NSEMDCP50"}


def index_summary(close: pd.Series, expected_date) -> dict | None:
    close = pd.to_numeric(close, errors="coerce").dropna()
    if len(close) < 25 or close.index[-1] != expected_date:
        return None
    latest = float(close.iloc[-1])
    day_pct = (latest / float(close.iloc[-2]) - 1) * 100
    five_pct = (latest / float(close.iloc[-6]) - 1) * 100
    ema20 = float(close.ewm(span=20, adjust=False).mean().iloc[-1])
    trend = "Bullish" if latest > ema20 and five_pct > 0 else (
        "Bearish" if latest < ema20 and five_pct < 0 else "Mixed")
    return {"close": round(latest, 2), "day_pct": round(day_pct, 2),
            "five_day_pct": round(five_pct, 2), "ema20": round(ema20, 2), "trend": trend}


def build_market_analysis(nifty: pd.DataFrame, rows: list[dict], universe_size: int | None = None) -> dict:
    data_date = nifty.index[-1]
    indices = {"Nifty 50": index_summary(nifty["Close"], data_date)}
    index_errors = {}
    for name, ticker in INDEX_SYMBOLS.items():
        if name == "Nifty 50":
            continue
        try:
            frame = yf.download(ticker, period="3mo", interval="1d", auto_adjust=True,
                                progress=False, timeout=20)
            if isinstance(frame.columns, pd.MultiIndex):
                frame.columns = frame.columns.get_level_values(0)
            frame = frame.loc[:data_date]
            indices[name] = index_summary(frame["Close"], data_date)
            if indices[name] is None:
                LOG.warning("Index %s has no completed candle matching %s", name, data_date)
                index_errors[name] = f"Provider returned no completed candle for {pd.Timestamp(data_date).date()}"
        except Exception as exc:
            LOG.warning("Index %s unavailable: %s", name, exc)
            indices[name] = None
            index_errors[name] = f"Provider request failed: {exc}"

    market = pd.DataFrame(rows)
    advances = int((market["day_return_pct"] > 0).sum()) if not market.empty else 0
    declines = int((market["day_return_pct"] < 0).sum()) if not market.empty else 0
    unchanged = len(market) - advances - declines
    ratio = round(advances / declines, 2) if declines else None
    considered = universe_size or len(market)
    coverage_pct = round(len(market) / considered * 100, 2) if considered else 0
    sectors = []
    if not market.empty and "industry" in market:
        valid = market.dropna(subset=["industry"])
        grouped = valid.groupby("industry")["five_day_return_pct"].agg(["mean", "count"])
        for industry, item in grouped.iterrows():
            if item["count"] >= 3:
                sectors.append({"sector": industry, "five_day_pct": round(float(item["mean"]), 2),
                                "vs_nifty_pct": round(float(item["mean"]) -
                                    float((nifty["Close"].iloc[-1] / nifty["Close"].iloc[-6] - 1) * 100), 2),
                                "stocks": int(item["count"])})
        sectors.sort(key=lambda row: row["five_day_pct"], reverse=True)

    return {
        "date": str(pd.Timestamp(data_date).date()),
        "indices": indices,
        "index_errors": index_errors,
        "breadth": {"advances": advances, "declines": declines,
                    "unchanged": unchanged, "ratio": ratio, "coverage": len(market),
                    "considered": considered, "missing": max(0, considered - len(market)),
                    "coverage_pct": coverage_pct,
                    "advance_pct": round(advances / len(market) * 100, 2) if len(market) else None,
                    "status": "complete" if coverage_pct >= 90 else "insufficient_data"},
        "sectors": sectors,
        "strongest_5": sectors[:5],
        "weakest_5": list(reversed(sectors[-5:])),
        "sector_method": "Equal-weight average 5-session return of current Nifty 500 constituents, grouped by NSE Industry; a proxy, not an official sector index.",
    }
