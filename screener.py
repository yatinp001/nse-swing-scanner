"""Rank up to ten eligible Nifty 500 bullish swing setups each week."""

from __future__ import annotations

import argparse
import io
import json
import logging
import math
import os
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import requests
import yfinance as yf


NIFTY_500_URLS = (
    "https://nsearchives.nseindia.com/content/indices/ind_nifty500list.csv",
    "https://www.niftyindices.com/IndexConstituent/ind_nifty500list.csv",
)
REQUIRED = {"Open", "High", "Low", "Close", "Volume"}
LOG = logging.getLogger(__name__)
RISK_FRACTION = 0.01
MIN_COVERAGE = 0.90
IST = ZoneInfo("Asia/Kolkata")


@contextmanager
def scan_file_lock(output_dir: Path):
    """Prevent a scheduled CLI scan and a dashboard scan from overlapping."""
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / "scan.lock"
    with path.open("a+b") as stream:
        stream.seek(0)
        stream.write(b"0")
        stream.flush()
        stream.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError("A scheduled or manual scan is already running") from exc
        try:
            yield
        finally:
            stream.seek(0)
            if os.name == "nt":
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


def constituents() -> list[str]:
    return constituent_frame()["Symbol"].dropna().astype(str).str.strip().unique().tolist()


def constituent_frame() -> pd.DataFrame:
    for url in NIFTY_500_URLS:
        try:
            response = requests.get(url, timeout=15, headers={"User-Agent": "Mozilla/5.0"})
            response.raise_for_status()
            frame = pd.read_csv(io.BytesIO(response.content))
            if {"Symbol", "Industry"}.issubset(frame.columns):
                return frame
        except (requests.RequestException, ValueError) as exc:
            LOG.warning("Constituent download failed from %s: %s", url, exc)
    raise RuntimeError("Could not load Nifty 500 constituents; use --symbols to scan a custom list")


def clean_history(frame: pd.DataFrame, require_volume: bool = True) -> pd.DataFrame:
    frame = frame.copy()
    frame = frame.loc[:, ~frame.columns.duplicated()]
    if not REQUIRED.issubset(frame.columns):
        raise ValueError(f"Missing OHLCV fields: {REQUIRED - set(frame.columns)}")
    frame = frame[sorted(REQUIRED)].apply(pd.to_numeric, errors="coerce")
    frame = frame.dropna(subset=["High", "Low", "Close", "Volume"])
    frame = frame[frame["Close"] > 0]
    # Yahoo can publish completed index OHLC with zero reported index volume.
    # Stock volume remains mandatory for liquidity and breakout checks.
    frame = frame[frame["Volume"] > 0] if require_volume else frame[frame["Volume"] >= 0]
    return frame.sort_index()


def download_batch(symbols: list[str], period: str = "1y") -> dict[str, pd.DataFrame]:
    tickers = [f"{symbol}.NS" for symbol in symbols]
    raw = yf.download(
        tickers=tickers, period=period, interval="1d", auto_adjust=True,
        group_by="ticker", threads=False, progress=False, timeout=25,
    )
    result = {}
    for symbol, ticker in zip(symbols, tickers):
        try:
            part = raw[ticker] if isinstance(raw.columns, pd.MultiIndex) else raw
            history = clean_history(part)
            if not history.empty:
                result[symbol] = history
        except (KeyError, ValueError) as exc:
            LOG.warning("Skipping %s: %s", symbol, exc)
    return result


def analyse(symbol: str, stock: pd.DataFrame, nifty: pd.DataFrame) -> dict | None:
    """Use only completed daily candles and prior candles for reference levels."""
    if len(stock) < 70 or len(nifty) < 15:
        return None
    common = stock.index.intersection(nifty.index)
    if len(common) < 15 or stock.index[-1] != nifty.index[-1]:
        return None
    stock = stock.loc[:common[-1]]
    nifty = nifty.loc[common]
    close, high, low, volume = (stock[c] for c in ("Close", "High", "Low", "Volume"))
    ema20 = close.ewm(span=20, adjust=False).mean().iloc[-1]
    ema50 = close.ewm(span=50, adjust=False).mean().iloc[-1]
    ema200 = close.ewm(span=200, adjust=False).mean().iloc[-1] if len(close) >= 200 else np.nan
    ema20_slope = (ema20 / close.ewm(span=20, adjust=False).mean().iloc[-6] - 1) * 100
    delta = close.diff()
    avg_gain = delta.clip(lower=0).ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    avg_loss = (-delta.clip(upper=0)).ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    rsi_series = 100 - 100 / (1 + avg_gain / avg_loss.replace(0, np.nan))
    rsi_series = rsi_series.mask((avg_loss == 0) & (avg_gain > 0), 100)
    rsi_series = rsi_series.mask((avg_loss == 0) & (avg_gain == 0), 50)
    rsi = rsi_series.iloc[-1]
    avg_volume = volume.iloc[-21:-1].mean()
    avg_traded_value = float((close.iloc[-21:-1] * volume.iloc[-21:-1]).mean())
    liquidity_ok = avg_traded_value >= 10_000_000
    resistance10 = high.iloc[-11:-1].max()
    resistance5 = high.iloc[-6:-1].max()
    resistance20 = high.iloc[-21:-1].max()
    price = float(close.iloc[-1])
    volume_ratio = float(volume.iloc[-1] / avg_volume) if avg_volume > 0 else 0
    stock_return = price / float(stock.loc[common[-11], "Close"]) - 1
    nifty_return = float(nifty["Close"].iloc[-1] / nifty["Close"].iloc[-11] - 1)
    relative_strength = stock_return - nifty_return
    relative5 = (price / float(stock.loc[common[-6], "Close"]) -
                 float(nifty["Close"].iloc[-1] / nifty["Close"].iloc[-6])) * 100
    relative20 = ((price / float(stock.loc[common[-21], "Close"])) -
                  float(nifty["Close"].iloc[-1] / nifty["Close"].iloc[-21])) * 100 if len(common) >= 21 else np.nan
    fast = close.ewm(span=12, adjust=False).mean()
    slow = close.ewm(span=26, adjust=False).mean()
    macd = fast - slow
    signal = macd.ewm(span=9, adjust=False).mean()
    histogram = macd - signal
    crossed = bool(macd.iloc[-2] <= signal.iloc[-2] and macd.iloc[-1] > signal.iloc[-1])
    positive_momentum = bool(histogram.iloc[-1] > 0 and histogram.iloc[-1] > histogram.iloc[-2])
    macd_ok = crossed or positive_momentum

    trend_ok = price > ema20 and price > ema50
    rsi_ok = 55 <= rsi <= 68
    volume_ok = volume_ratio >= 1.5
    breakout_ok = price > resistance10
    relative_ok = relative_strength > 0
    all_conditions = trend_ok and rsi_ok and volume_ok and breakout_ok and relative_ok and macd_ok

    # Indicative next-session entry and stop; recheck both against live prices.
    entry = price
    stop = float(low.iloc[-1])
    risk = entry - stop
    target = entry + 2 * risk if risk > 0 else np.nan
    target_1r = entry + risk if risk > 0 else np.nan
    older_high = float(high.iloc[-61:-1].max())
    risk_ok = bool(risk > 0 and risk / entry <= 0.08 and not (entry < older_high < target))

    # Component weights: trend 20, RSI 15, volume 20, breakout 20, relative 15, MACD 10.
    trend_points = (10 if price > ema20 else 0) + (10 if price > ema50 else 0)
    rsi_points = 15 if 58 <= rsi <= 65 else (12 if rsi_ok else (6 if 50 <= rsi < 55 else 0))
    volume_points = (min(20, 15 + 5 * (volume_ratio - 1.5)) if volume_ok
                     else (8 if volume_ratio >= 1.2 else 0))
    breakout_pct = (price / resistance10 - 1) * 100
    breakout_points = (min(20, 15 + 5 * max(0, breakout_pct)) if breakout_ok
                       else (8 if breakout_pct >= -1 else 0))
    relative_pct = relative_strength * 100
    relative_points = (min(15, 10 + relative_pct * 5 / 3) if relative_ok
                       else (5 if relative_pct >= -1 else 0))
    macd_points = 10 if crossed else (8 if positive_momentum else (4 if histogram.iloc[-1] > 0 else 0))
    score = round(float(trend_points + rsi_points + volume_points + breakout_points
                        + relative_points + macd_points), 1)
    eligible = bool(all_conditions and risk_ok and liquidity_ok and score >= 80)
    status = ("Strong candidate" if eligible else
              "Incomplete setup" if score >= 80 and rsi <= 70 else
              "Watchlist" if score >= 70 and rsi <= 70 else "Reject")
    return {
        "symbol": symbol, "date": str(pd.Timestamp(stock.index[-1]).date()),
        "score": score, "status": status, "eligible": eligible,
        "close": round(entry, 2), "ema20": round(float(ema20), 2),
        "ema50": round(float(ema50), 2), "ema200": round(float(ema200), 2) if np.isfinite(ema200) else np.nan,
        "ema20_slope_pct": round(float(ema20_slope), 2),
        "open": round(float(stock["Open"].iloc[-1]), 2),
        "high": round(float(high.iloc[-1]), 2), "low": round(float(low.iloc[-1]), 2),
        "volume": int(volume.iloc[-1]), "day_change_pct": round((price / float(close.iloc[-2]) - 1) * 100, 2),
        "rsi14": round(float(rsi), 1),
        "volume_x": round(volume_ratio, 2), "breakout_10d": round(resistance10, 2),
        "avg_volume_20d": round(float(avg_volume), 0),
        "avg_traded_value_20d": round(avg_traded_value, 2), "liquidity_ok": liquidity_ok,
        "breakout_5d": round(float(resistance5), 2), "breakout_20d": round(float(resistance20), 2),
        "relative_10d_pct": round(relative_strength * 100, 2),
        "relative_5d_pct": round(float(relative5), 2),
        "relative_20d_pct": round(float(relative20), 2) if np.isfinite(relative20) else np.nan,
        "macd": round(float(macd.iloc[-1]), 3),
        "macd_signal": round(float(signal.iloc[-1]), 3),
        "macd_ok": macd_ok, "all_conditions": bool(all_conditions), "risk_ok": risk_ok,
        "stop": round(stop, 2), "target_2r": round(target, 2) if risk > 0 else np.nan,
        "target_1r": round(target_1r, 2) if risk > 0 else np.nan,
        "entry_zone_low": round(float(resistance10), 2), "entry_zone_high": round(entry, 2),
        "risk_pct": round(risk / entry * 100, 2),
        "trend_points": trend_points, "rsi_points": rsi_points,
        "volume_points": round(volume_points, 1), "breakout_points": round(breakout_points, 1),
        "relative_points": round(relative_points, 1), "macd_points": macd_points,
    }


def align_histories_to_benchmark(histories: dict[str, pd.DataFrame], benchmark_date) -> dict[str, pd.DataFrame]:
    """Keep only sessions no later than the benchmark's last completed daily candle."""
    return {symbol: frame.loc[:benchmark_date] for symbol, frame in histories.items()}


def completed_benchmark_history(nifty: pd.DataFrame, now: datetime) -> pd.DataFrame:
    """Exclude today's possibly unfinished index candle before the NSE close."""
    if now.weekday() < 5 and now.hour < 16:
        return nifty.loc[nifty.index.date < now.date()]
    return nifty


def run(symbols: list[str], batch_size: int = 25,
        industry_map: dict[str, str] | None = None, company_map: dict[str, str] | None = None,
        progress=None, last_data_date: str | None = None) -> pd.DataFrame:
    symbols = list(dict.fromkeys(symbols))
    if not symbols:
        raise ValueError("No symbols supplied")
    now = datetime.now(IST)
    nifty_data = yf.download("^NSEI", period="6mo", interval="1d", auto_adjust=True,
                             progress=False, timeout=25)
    if isinstance(nifty_data.columns, pd.MultiIndex):
        nifty_data.columns = nifty_data.columns.get_level_values(0)
    nifty = completed_benchmark_history(clean_history(nifty_data, require_volume=False), now)
    if nifty.empty:
        raise RuntimeError("Nifty 50 data unavailable")
    if last_data_date == str(pd.Timestamp(nifty.index[-1]).date()):
        raise RuntimeError("No new completed NSE session since the last verified scan")
    age = (pd.Timestamp.now(tz="Asia/Kolkata").date() - pd.Timestamp(nifty.index[-1]).date()).days
    if age > 5:
        raise RuntimeError(f"Nifty 50 data is {age} days old; refusing a stale shortlist")
    rows = []
    market_rows = []
    histories: dict[str, pd.DataFrame] = {}
    for start in range(0, len(symbols), batch_size):
        batch = symbols[start:start + batch_size]
        LOG.info("Downloading %s-%s of %s", start + 1, start + len(batch), len(symbols))
        try:
            histories.update(download_batch(batch))
        except Exception as exc:
            LOG.warning("Batch failed: %s", exc)
        if progress:
            progress(min(start + len(batch), len(symbols)), len(symbols), "downloading")
    # Providers can publish stock candles before the matching benchmark candle.
    # Analyse only the last completed Nifty session; never mix calendar dates.
    histories = align_histories_to_benchmark(histories, nifty.index[-1])
    missing = [symbol for symbol in symbols if symbol not in histories or
               len(histories[symbol]) < 70 or histories[symbol].index[-1] != nifty.index[-1]]
    for start in range(0, len(missing), 10):
        retry_batch = missing[start:start + 10]
        try:
            histories.update(download_batch(retry_batch))
        except Exception as exc:
            LOG.warning("Retry failed for %s: %s", retry_batch, exc)
    histories = align_histories_to_benchmark(histories, nifty.index[-1])
    if progress:
        progress(len(symbols), len(symbols), "scoring")
    failed = []
    for symbol in symbols:
        history = histories.get(symbol)
        if history is None or len(history) < 70 or history.index[-1] != nifty.index[-1]:
            failed.append(symbol)
            continue
        try:
            if len(history) >= 6 and history.index[-1] == nifty.index[-1]:
                close_series = history["Close"]
                market_rows.append({
                    "symbol": symbol,
                    "industry": (industry_map or {}).get(symbol),
                    "day_return_pct": float((close_series.iloc[-1] / close_series.iloc[-2] - 1) * 100),
                    "five_day_return_pct": float((close_series.iloc[-1] / close_series.iloc[-6] - 1) * 100),
                })
            row = analyse(symbol, history, nifty)
            if row:
                row["industry"] = (industry_map or {}).get(symbol, "")
                row["company"] = (company_map or {}).get(symbol, "")
                rows.append(row)
        except Exception as exc:
            LOG.warning("Analysis failed for %s: %s", symbol, exc)
            failed.append(symbol)
    if not rows:
        ranked = pd.DataFrame()
    else:
        ranked = pd.DataFrame(rows).sort_values(
        ["eligible", "score", "relative_10d_pct", "volume_x", "symbol"],
        ascending=[False, False, False, False, True],
    ).reset_index(drop=True)
    from market_analysis import build_market_analysis
    coverage = len(market_rows) / len(symbols)
    quality = {"source": "Yahoo Finance", "data_date": str(pd.Timestamp(nifty.index[-1]).date()),
               "attempted": len(symbols), "successful": len(market_rows), "failed": len(failed),
               "missing_candles": len(failed), "coverage_pct": round(coverage * 100, 2),
               "failed_symbols": failed, "sufficient": coverage >= MIN_COVERAGE}
    ranked.attrs["scan_quality"] = quality
    ranked.attrs["market_analysis"] = build_market_analysis(nifty, market_rows, len(symbols))
    ranked.attrs["histories"] = histories
    return ranked


def update_signal_outcomes(output_dir: Path, histories: dict[str, pd.DataFrame]) -> None:
    """Append execution outcomes; original signal records remain immutable."""
    signals = output_dir / "signals.jsonl"
    updates = output_dir / "signal_outcomes.jsonl"
    if not signals.exists():
        return
    known = set()
    if updates.exists():
        for line in updates.read_text(encoding="utf-8").splitlines():
            try:
                row = json.loads(line)
                known.add((row["date"], row["symbol"]))
            except (ValueError, KeyError):
                pass
    with updates.open("a", encoding="utf-8") as stream:
        for line in signals.read_text(encoding="utf-8").splitlines():
            signal = json.loads(line)
            key = (signal["date"], signal["symbol"])
            if key in known or signal["symbol"] not in histories:
                continue
            future = histories[signal["symbol"]]
            future = future[future.index > pd.Timestamp(signal["date"])].head(5)
            if future.empty:
                continue
            entry = float(future["Open"].iloc[0])
            stop = float(signal["stop"])
            risk = entry - stop
            outcome = None
            if risk <= 0 or risk / entry > .08:
                outcome = {"outcome": "no trade", "reason": "next open invalidated risk"}
            else:
                target = entry + 2 * risk
                for date, bar in future.iterrows():
                    if bar["Open"] <= stop:
                        outcome = {"outcome": "stop-loss hit", "exit": float(bar["Open"]), "reason": "gap stop"}
                    elif bar["Open"] >= target:
                        outcome = {"outcome": "target hit", "exit": float(bar["Open"]), "reason": "gap target"}
                    elif bar["Low"] <= stop:
                        outcome = {"outcome": "stop-loss hit", "exit": stop, "reason": "stop before target"}
                    elif bar["High"] >= target:
                        outcome = {"outcome": "target hit", "exit": target, "reason": "target"}
                    elif len(future) == 5 and date == future.index[-1]:
                        outcome = {"outcome": "expired", "exit": float(bar["Close"]), "reason": "five-session time exit"}
                    if outcome:
                        outcome["exit_date"] = str(pd.Timestamp(date).date())
                        outcome["entry"] = round(entry * 1.001, 2)
                        if "exit" in outcome:
                            net_exit = outcome["exit"] * .999
                            outcome["net_pnl_per_share"] = round(net_exit - entry * 1.001 -
                                (entry * 1.001 + net_exit) * .0015, 2)
                        break
            if outcome:
                stream.write(json.dumps({"date": signal["date"], "symbol": signal["symbol"], **outcome}) + "\n")


def save_results(ranked: pd.DataFrame, output_dir: Path) -> tuple[Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    quality = ranked.attrs.get("scan_quality")
    if quality and not quality["sufficient"]:
        raise RuntimeError(f"Incomplete provider data: {quality['successful']}/{quality['attempted']} "
                           f"symbols ({quality['coverage_pct']}%). Existing results kept.")
    if quality:
        from repository import persist_scan
        persist_scan(ranked, output_dir, db_path=output_dir / "scanner.sqlite3")
    scores_path = output_dir / "all_scores.csv"
    pick_path = output_dir / "weekly_top10.csv"
    ranked.to_csv(scores_path, index=False)
    if quality:
        (output_dir / "scan_status.json").write_text(json.dumps({**quality,
            "status": "complete", "scanned_at": datetime.now(IST).isoformat()}, indent=2), encoding="utf-8")
        with (output_dir / "scan_history.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps({**quality, "scanned_at": datetime.now(IST).isoformat(),
                                     "eligible": int(ranked["eligible"].sum())}) + "\n")
    signals_path = output_dir / "signals.jsonl"
    existing = set()
    if signals_path.exists():
        for line in signals_path.read_text(encoding="utf-8").splitlines():
            try:
                signal = json.loads(line)
                existing.add((signal["date"], signal["symbol"]))
            except (ValueError, KeyError):
                LOG.warning("Ignoring invalid historical signal record")
    market = ranked.attrs.get("market_analysis", {})
    nifty_index = market.get("indices", {}).get("Nifty 50") or {}
    with signals_path.open("a", encoding="utf-8") as stream:
        if not ranked.empty:
            for row in ranked[ranked["eligible"]].to_dict(orient="records"):
                if not all(key in row for key in ("close", "stop", "target_1r", "target_2r")):
                    continue
                if (row["date"], row["symbol"]) in existing:
                    continue
                stream.write(json.dumps({"date": row["date"], "symbol": row["symbol"],
                    "score": row["score"], "entry": row["close"], "stop": row["stop"],
                    "target_1r": row["target_1r"], "target_2r": row["target_2r"],
                    "market_trend": nifty_index.get("trend"),
                    "indicators": {key: row.get(key) for key in
                        ("rsi14", "ema20", "ema50", "volume_x", "relative_10d_pct", "macd")},
                    "source": "Yahoo Finance", "outcome": "open"}) + "\n")
    if ranked.attrs.get("histories"):
        update_signal_outcomes(output_dir, ranked.attrs["histories"])
        if quality:
            from repository import import_signal_outcomes
            import_signal_outcomes(output_dir, output_dir / "scanner.sqlite3")
    if "market_analysis" in ranked.attrs:
        (output_dir / "market_analysis.json").write_text(
            json.dumps(ranked.attrs["market_analysis"], indent=2), encoding="utf-8")
    eligible = ranked[ranked["eligible"]] if not ranked.empty else ranked
    latest_date = pd.Timestamp(ranked["date"].iloc[0]) if not ranked.empty else None
    # Friday close selects for the coming week; Monday–Thursday keep that week's pick.
    selection_monday = None
    if latest_date is not None:
        days_to_monday = 7 - latest_date.weekday() if latest_date.weekday() >= 4 else -latest_date.weekday()
        selection_monday = (latest_date.date() + timedelta(days=int(days_to_monday))).isoformat()
    keep_existing = False
    if selection_monday is not None and pick_path.exists():
        try:
            previous = pd.read_csv(pick_path)
            if not previous.empty:
                keep_existing = previous["selection_week"].iloc[0] == selection_monday
        except (pd.errors.EmptyDataError, KeyError, ValueError):
            pass
    if not keep_existing:
        new_pick = eligible.head(10).copy()
        new_pick["selection_week"] = selection_monday
        new_pick.to_csv(pick_path, index=False)
    elif not ranked.empty:
        # Add newly introduced fields to a locked shortlist without changing its members.
        missing = [column for column in ranked.columns if column not in previous.columns]
        if missing:
            lookup = ranked.set_index(["symbol", "date"])
            for column in missing:
                previous[column] = [
                    lookup.at[(row.symbol, row.date), column]
                    if (row.symbol, row.date) in lookup.index else pd.NA
                    for row in previous.itertuples(index=False)
                ]
            previous.to_csv(pick_path, index=False)
    return scores_path, pick_path


def position_plan(capital: float, entry: float, stop: float) -> dict[str, float | int]:
    """Cash delivery quantity capped by 1% planned risk and available capital."""
    if capital <= 0 or entry <= 0 or stop < 0 or stop >= entry:
        raise ValueError("Capital and entry must be positive; stop must be below entry")
    risk_per_share = entry - stop
    by_risk = math.floor(capital * RISK_FRACTION / risk_per_share)
    by_cash = math.floor(capital / entry)
    quantity = max(0, min(by_risk, by_cash))
    return {
        "quantity": quantity,
        "investment": round(quantity * entry, 2),
        "planned_risk": round(quantity * risk_per_share, 2),
        "risk_budget": round(capital * RISK_FRACTION, 2),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=0, help="Scan only first N symbols (quick check)")
    parser.add_argument("--symbols", nargs="+", help="Scan these NSE symbols instead of Nifty 500")
    parser.add_argument("--output-dir", type=Path, default=Path("output"))
    parser.add_argument("--capital", type=float, help="Cash capital in INR for 1%% risk sizing")
    parser.add_argument("--reprocess-completed-date", action="store_true",
                        help="Reprocess the last completed benchmark date after a strategy/data fix; snapshot version must be new")
    args = parser.parse_args()
    if (args.symbols or args.limit) and args.output_dir == Path("output"):
        parser.error("Partial scans require --output-dir outside the production output directory")
    if args.capital is not None and args.capital <= 0:
        parser.error("--capital must be positive")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    universe = constituent_frame() if not args.symbols else None
    symbols = args.symbols or universe["Symbol"].dropna().astype(str).str.strip().unique().tolist()
    industry_map = (dict(zip(universe["Symbol"], universe["Industry"])) if universe is not None else {})
    company_map = (dict(zip(universe["Symbol"], universe["Company Name"]))
                   if universe is not None and "Company Name" in universe else {})
    if args.limit:
        symbols = symbols[:args.limit]
    status_path = args.output_dir / "scan_status.json"
    previous_status = json.loads(status_path.read_text(encoding="utf-8")) if status_path.exists() else {}
    try:
        with scan_file_lock(args.output_dir):
            ranked = run(symbols, industry_map=industry_map, company_map=company_map,
                         last_data_date=(previous_status.get("data_date") if previous_status.get("status") == "complete"
                                         and not args.reprocess_completed_date else None))
            scores_path, pick_path = save_results(ranked, args.output_dir)
    except RuntimeError as exc:
        if "No new completed NSE session" in str(exc):
            print(f"Skipped: {exc}")
            raise SystemExit(75) from exc
        raise
    try:
        pick = pd.read_csv(pick_path)
    except pd.errors.EmptyDataError:
        pick = pd.DataFrame()
    if pick.empty:
        print("No eligible weekly candidates. See all_scores.csv for the watchlist.")
    else:
        print(f"Weekly top {len(pick)} (locked for the selection week):")
        print(pick.to_string(index=False))
        if args.capital is not None:
            print(f"Cash delivery plans for ₹{args.capital:,.2f} (each stock considered separately):")
            for _, row in pick.iterrows():
                print(f"{row['symbol']}: {position_plan(args.capital, float(row['close']), float(row['stop']))}")
    print(f"Scores: {scores_path.resolve()}\nWeekly top 10: {pick_path.resolve()}")
    print("Recheck live entry, stop and 2R space before trading.")


if __name__ == "__main__":
    main()
