"""Historical top-ranked weekly setup backtest with next-open execution."""

from __future__ import annotations

import argparse
import json
import logging
import math
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import yfinance as yf

from screener import analyse, clean_history, constituent_frame, download_batch
from market_analysis import INDEX_SYMBOLS, index_summary
from portfolio_engine import PortfolioConfig, select_portfolio, market_regime, _correlation


LOG = logging.getLogger(__name__)
DEFAULT_CHARGES_BPS = 15.0
DEFAULT_SLIPPAGE_BPS = 10.0


def simulate_trade(signal: dict, future: pd.DataFrame, capital: float,
                   charges_bps: float, slippage_bps: float,
                   allocation_pct: float = 100.0, risk_pct: float = 1.0,
                   require_full_allocation: bool = False) -> dict | None:
    """Enter next open; resolve same-bar stop/target ambiguity against the trade."""
    if len(future) < 5:
        return None
    entry = float(future.iloc[0]["Open"]) * (1 + slippage_bps / 10_000)
    stop = float(signal["stop"])
    risk = entry - stop
    if risk <= 0 or risk / entry > .08:
        return None
    target = float(signal.get("target_optimized", entry + 2 * risk))
    if "target_optimized" in signal:
        sell_target = target * (1 - slippage_bps / 10_000)
        sell_stop = stop * (1 - slippage_bps / 10_000)
        net_reward = sell_target - entry - (sell_target + entry) * charges_bps / 10_000
        net_loss = entry - sell_stop + (entry + sell_stop) * charges_bps / 10_000
        if entry >= target or net_loss <= 0 or net_reward / net_loss < 2:
            return None
    estimated_stop_exit = stop * (1 - slippage_bps / 10_000)
    estimated_loss_per_share = (entry - estimated_stop_exit
                                + (entry + estimated_stop_exit) * charges_bps / 10_000)
    cash_quantity = math.floor(capital * allocation_pct / 100 / (entry * (1 + charges_bps / 10_000)))
    quantity = min(math.floor(capital * risk_pct / 100 / estimated_loss_per_share), cash_quantity)
    if require_full_allocation and quantity < cash_quantity:
        return None
    if quantity < 1:
        return None
    for days, (_, bar) in enumerate(future.iloc[:5].iterrows(), start=1):
        open_price, high, low = float(bar["Open"]), float(bar["High"]), float(bar["Low"])
        if open_price <= stop:
            raw_exit, reason = open_price, "gap stop"
        elif open_price >= target:
            raw_exit, reason = open_price, "gap target"
        elif low <= stop:
            raw_exit, reason = stop, "stop"
        elif high >= target:
            raw_exit, reason = target, "target"
        elif days == 5:
            raw_exit, reason = float(bar["Close"]), "time exit"
        else:
            continue
        exit_price = raw_exit * (1 - slippage_bps / 10_000)
        charges = quantity * (entry + exit_price) * charges_bps / 10_000
        gross_pnl = quantity * (raw_exit - open_price if days == 1 else raw_exit - float(future.iloc[0]["Open"]))
        net_pnl = quantity * (exit_price - entry) - charges
        return {
            "symbol": signal["symbol"], "signal_date": signal["date"],
            "entry_date": str(pd.Timestamp(future.index[0]).date()),
            "exit_date": str(pd.Timestamp(future.index[days - 1]).date()),
            "entry": round(entry, 2), "stop": round(stop, 2),
            "target_2r": round(target, 2), "exit": round(exit_price, 2),
            "quantity": quantity, "holding_sessions": days, "exit_reason": reason,
            "gross_pnl": round(gross_pnl, 2), "charges": round(charges, 2),
            "net_pnl": round(net_pnl, 2),
            "net_return_pct": round(net_pnl / (quantity * entry) * 100, 3),
            "signal_score": signal["score"],
            "allocation_pct": allocation_pct,
            "risk_pct": risk_pct,
        }
    return None


def historical_market(date, histories: dict, indices: dict, universe_size: int) -> dict:
    """Build a dated regime snapshot using only candles available by that date."""
    snapshots = {}
    for name, frame in indices.items():
        previous = frame.loc[:date]
        snapshots[name] = index_summary(previous["Close"], date) if not previous.empty else None
    observed = []
    for frame in histories.values():
        previous = frame.loc[:date]
        if len(previous) >= 2 and previous.index[-1] == date:
            observed.append(float(previous["Close"].iloc[-1]) > float(previous["Close"].iloc[-2]))
    return {"indices": snapshots, "breadth": {
        "coverage_pct": round(len(observed) / universe_size * 100, 2) if universe_size else 0,
        "advance_pct": round(sum(observed) / len(observed) * 100, 2) if observed else None}}


def performance(trades: list[dict], initial_capital: float) -> dict:
    winners = [trade for trade in trades if trade["net_pnl"] > 0]
    losers = [trade for trade in trades if trade["net_pnl"] < 0]
    capital = peak = initial_capital
    worst_drawdown = 0.0
    for trade in trades:
        capital += trade["net_pnl"]
        peak = max(peak, capital)
        worst_drawdown = max(worst_drawdown, (peak - capital) / peak * 100)
    gains = sum(trade["net_pnl"] for trade in winners)
    losses = -sum(trade["net_pnl"] for trade in losers)
    return {
        "total_trades": len(trades), "winning_trades": len(winners),
        "losing_trades": len(losers),
        "loss_rate_pct": round(len(losers) / len(trades) * 100, 2) if trades else None,
        "near_breakeven_trades": sum(abs(t["net_return_pct"]) <= .25 for t in trades),
        "win_rate_pct": round(len(winners) / len(trades) * 100, 2) if trades else None,
        "average_profit_pct": round(sum(t["net_return_pct"] for t in winners) / len(winners), 2) if winners else None,
        "average_loss_pct": round(sum(t["net_return_pct"] for t in losers) / len(losers), 2) if losers else None,
        "profit_factor": round(gains / losses, 2) if losses else None,
        "max_drawdown_pct": round(worst_drawdown, 2) if trades else None,
        "average_holding_sessions": round(sum(t["holding_sessions"] for t in trades) / len(trades), 2) if trades else None,
        "net_return_pct": round((capital / initial_capital - 1) * 100, 2) if trades else None,
        "gross_return_pct": round(sum(t.get("gross_pnl", t["net_pnl"] + t.get("charges", 0)) for t in trades) / initial_capital * 100, 2),
        "exposure_sessions": sum(t["holding_sessions"] for t in trades),
        "ending_capital": round(capital, 2),
        "total_charges": round(sum(t["charges"] for t in trades), 2),
    }


def run_backtest(symbols: list[str], weeks: int = 52, initial_capital: float = 100_000,
                 charges_bps: float = DEFAULT_CHARGES_BPS,
                 slippage_bps: float = DEFAULT_SLIPPAGE_BPS,
                 mode: str = "single", allocation_pct: float = 20.0,
                 max_positions: int = 5, minimum_score: float = 95.0,
                 portfolio_risk_pct: float = 1.0) -> tuple[dict, list[dict]]:
    if weeks < 1 or initial_capital <= 0 or charges_bps < 0 or slippage_bps < 0:
        raise ValueError("Weeks and capital must be positive; costs cannot be negative")
    portfolio_modes = ("basket", "equal_capital", "optimized", "risk_weighted", "diversified", "regime_filtered")
    if mode not in ("single", *portfolio_modes) or not 0 < allocation_pct <= 100 or not 1 <= max_positions <= 10 or not 0 <= minimum_score <= 100 or not 0 < portfolio_risk_pct <= 5:
        raise ValueError("Invalid backtest basket configuration")
    if mode in portfolio_modes and allocation_pct * max_positions > 100:
        raise ValueError("Basket allocation exceeds 100% of capital")
    industry_map = {}
    if mode in ("optimized", "diversified"):
        constituents = constituent_frame()
        industry_map = dict(zip(constituents["Symbol"], constituents["Industry"]))
    raw_nifty = yf.download("^NSEI", period="18mo", interval="1d", auto_adjust=True,
                            progress=False, timeout=25)
    if isinstance(raw_nifty.columns, pd.MultiIndex):
        raw_nifty.columns = raw_nifty.columns.get_level_values(0)
    nifty = clean_history(raw_nifty)
    indices = {"Nifty 50": nifty}
    if mode in ("optimized", "regime_filtered"):
        for name, ticker in INDEX_SYMBOLS.items():
            if name == "Nifty 50":
                continue
            try:
                raw = yf.download(ticker, period="18mo", interval="1d", auto_adjust=True,
                                  progress=False, timeout=25)
                if isinstance(raw.columns, pd.MultiIndex):
                    raw.columns = raw.columns.get_level_values(0)
                indices[name] = clean_history(raw)
            except Exception as exc:
                LOG.warning("Historical index %s unavailable: %s", name, exc)
                indices[name] = pd.DataFrame(columns=["Close"])
    now = datetime.now(ZoneInfo("Asia/Kolkata"))
    if now.weekday() < 5 and now.hour < 16:
        nifty = nifty[nifty.index.date < now.date()]
    histories = {}
    for start in range(0, len(symbols), 25):
        LOG.info("Backtest data %s-%s of %s", start + 1, min(start + 25, len(symbols)), len(symbols))
        try:
            histories.update(download_batch(symbols[start:start + 25], period="18mo"))
        except Exception as exc:
            LOG.warning("Data batch failed: %s", exc)
    if now.weekday() < 5 and now.hour < 16:
        histories = {symbol: frame[frame.index.date < now.date()] for symbol, frame in histories.items()}
    usable = sum(len(frame) >= 70 for frame in histories.values())
    if not symbols or usable / len(symbols) < .90:
        raise RuntimeError(f"Backtest history coverage insufficient: {usable}/{len(symbols)} symbols")
    dates = pd.Series(nifty.index, index=nifty.index)
    signal_dates = dates.groupby(dates.index.to_period("W-FRI")).last().tolist()[-weeks:]
    trades = []
    capital = initial_capital
    last_exit_date = None
    research_reasons = {}
    eligible_week_count = 0
    for date in signal_dates:
        if last_exit_date is not None and date < last_exit_date:
            continue
        prior_nifty = nifty.loc[:date]
        candidates = []
        for symbol, history in histories.items():
            previous = history.loc[:date]
            if previous.empty or previous.index[-1] != date:
                continue
            row = analyse(symbol, previous, prior_nifty)
            if row and row["eligible"]:
                if mode in ("optimized", "diversified"):
                    row["industry"] = industry_map.get(symbol) or "Unclassified"
                candidates.append(row)
        if mode in portfolio_modes:
            candidates = [row for row in candidates if row["score"] >= minimum_score]
        if not candidates:
            continue
        eligible_week_count += 1
        candidates.sort(key=lambda row: (-row["score"], -row["relative_10d_pct"],
                                         -row["volume_x"], row["symbol"]))
        if mode == "regime_filtered":
            regime = market_regime(historical_market(date, histories, indices, len(symbols)))
            if regime["name"] not in ("Bullish", "Strong Bullish"):
                continue
        selected_positions = {}
        if mode == "optimized":
            config = PortfolioConfig(capital=capital, max_portfolio_risk_pct=portfolio_risk_pct,
                                     max_positions=max_positions,
                                     max_stock_allocation_pct=allocation_pct,
                                     minimum_score=minimum_score,
                                     charges_bps=charges_bps, slippage_bps=slippage_bps)
            market = historical_market(date, histories, indices, len(symbols))
            portfolio = select_portfolio(pd.DataFrame(candidates), histories, market, config)
            reason = portfolio.get("reason", "selected")
            research_reasons[reason] = research_reasons.get(reason, 0) + 1
            for rejection in portfolio.get("rejections", {}).values():
                key = f"stock: {rejection}"
                research_reasons[key] = research_reasons.get(key, 0) + 1
            selected_positions = {item["symbol"]: item for item in portfolio["positions"]}
            candidates = [next(row for row in candidates if row["symbol"] == item["symbol"])
                          for item in portfolio["positions"]]
        # All positions in a basket use the same pre-entry capital and share a weekly cash limit.
        weekly_trades = []
        for selected in candidates:
            if mode == "diversified":
                sector = selected.get("industry") or "Unclassified"
                already = [item for item in weekly_trades if item.get("industry") == sector]
                if len(already) >= 2 or (len(already) + 1) * allocation_pct > 40:
                    continue
                correlations = [_correlation(histories[item["symbol"]], histories[selected["symbol"]],
                                             str(pd.Timestamp(date).date())) for item in weekly_trades]
                if any(value is None or abs(value) > .8 for value in correlations):
                    continue
            future = histories[selected["symbol"]].loc[histories[selected["symbol"]].index > date]
            signal = {**selected}
            if mode == "optimized":
                signal["target_optimized"] = selected_positions[selected["symbol"]]["target2"]
            risk_fraction = portfolio_risk_pct / max_positions
            if mode == "risk_weighted":
                previous = histories[selected["symbol"]].loc[:date].tail(15)
                high, low, close = previous["High"], previous["Low"], previous["Close"]
                true_range = pd.concat([(high - low).abs(), (high - close.shift()).abs(),
                                        (low - close.shift()).abs()], axis=1).max(axis=1)
                atr_pct = float(true_range.tail(14).mean() / close.iloc[-1] * 100)
                risk_fraction *= min(1.0, max(.25, 3.0 / atr_pct)) if atr_pct > 0 else .25
            trade = simulate_trade(signal, future, capital, charges_bps, slippage_bps,
                                   allocation_pct if mode in portfolio_modes else 100.0,
                                   risk_fraction if mode in portfolio_modes else 1.0,
                                   require_full_allocation=mode == "equal_capital")
            if trade:
                if mode == "diversified":
                    trade["industry"] = selected.get("industry") or "Unclassified"
                weekly_trades.append(trade)
            if len(weekly_trades) >= (max_positions if mode in portfolio_modes else 1):
                break
        if weekly_trades:
            trades.extend(weekly_trades)
            capital += sum(trade["net_pnl"] for trade in weekly_trades)
            last_exit_date = max(pd.Timestamp(trade["exit_date"]) for trade in weekly_trades)

    first = signal_dates[0] if signal_dates else None
    last = signal_dates[-1] if signal_dates else None
    benchmark = (round((float(nifty.loc[last, "Close"]) / float(nifty.loc[first, "Close"]) - 1) * 100, 2)
                 if first is not None and last is not None and first != last else None)
    split = signal_dates[len(signal_dates) // 2] if signal_dates else None
    validation_trades = [t for t in trades if split is not None and pd.Timestamp(t["signal_date"]) >= split]
    validation = performance(validation_trades, initial_capital)
    metrics = performance(trades, initial_capital)
    if mode in portfolio_modes:
        weekly_pnl = {}
        for trade in trades:
            weekly_pnl[trade["signal_date"]] = weekly_pnl.get(trade["signal_date"], 0) + trade["net_pnl"]
        equity = peak = initial_capital
        worst = 0.0
        for pnl in weekly_pnl.values():
            equity += pnl
            peak = max(peak, equity)
            worst = max(worst, (peak - equity) / peak * 100)
        metrics["max_drawdown_pct"] = round(worst, 2)
        metrics["basket_weeks"] = len(weekly_pnl)
        metrics["winning_basket_weeks"] = sum(pnl > 0 for pnl in weekly_pnl.values())
        metrics["losing_basket_weeks"] = sum(pnl < 0 for pnl in weekly_pnl.values())
        metrics["average_positions_per_basket"] = round(len(trades) / len(weekly_pnl), 2) if weekly_pnl else None
        metrics["five_position_weeks"] = sum(
            sum(t["signal_date"] == week for t in trades) == 5 for week in weekly_pnl)
    summary = {
        "strategy_version": 7 if mode == "optimized" else 4,
        "mode": mode,
        "metrics": metrics,
        "benchmark_return_pct": benchmark,
        "validation": {"start": str(pd.Timestamp(split).date()) if split is not None else None,
                       "trades": validation["total_trades"], "net_return_pct": validation["net_return_pct"],
                       "win_rate_pct": validation["win_rate_pct"],
                       "method": "Chronological second half, unchanged strategy and weights"},
        "assumptions": {
            "signal": "Last trading close of each week, using only data available then",
            "selection": (f"Up to {max_positions} eligible stocks with score >= {minimum_score}; "
                          f"{allocation_pct}% capital per stock; {mode} filters applied" if mode in portfolio_modes else
                          "Highest-scoring eligible stock; one cash trade per week"),
            "allocation_pct_per_stock": allocation_pct if mode in portfolio_modes else 100,
            "max_positions": max_positions if mode in portfolio_modes else 1,
            "minimum_score": minimum_score if mode in portfolio_modes else 80,
            "entry": "Next session open plus slippage",
            "exit": "Stop, 2R target, or fifth session close; stop wins if both hit in one bar",
            "charges_bps_per_side": charges_bps,
            "slippage_bps_per_side": slippage_bps,
            "initial_capital": initial_capital,
            "risk_per_trade_pct": portfolio_risk_pct / max_positions if mode in portfolio_modes else 1,
            "max_portfolio_risk_pct": portfolio_risk_pct if mode in portfolio_modes else 1,
            "risk_weighting": "inverse ATR percentage, capped at equal slot risk" if mode == "risk_weighted" else None,
            "equal_capital_rule": "Requires the full integer-share quantity up to each equal cash cap while respecting its risk slot; otherwise skips the candidate" if mode == "equal_capital" else None,
            "weeks_requested": weeks,
            "weeks_evaluated": len(signal_dates),
            "universe_size": len(symbols),
            "coverage_symbols": len(histories),
            "bias_note": "Uses today's Nifty 500 members for past dates (survivorship bias); adjusted Yahoo data and daily bars are approximations. Closed-trade drawdown excludes intratrade swings.",
        },
        "range": {"first_signal": str(pd.Timestamp(signal_dates[0]).date()) if signal_dates else None,
                  "last_signal": str(pd.Timestamp(signal_dates[-1]).date()) if signal_dates else None},
        "research_diagnostics": {"weeks_with_score_qualified_candidates": eligible_week_count,
                                 "reasons": research_reasons} if mode == "optimized" else None,
    }
    return summary, trades


def save_backtest(summary: dict, trades: list[dict], output: Path) -> None:
    output.mkdir(parents=True, exist_ok=True)
    prefix = "" if summary.get("mode") == "single" else f"{summary['mode']}_" if summary.get("mode") != "basket" else "basket_"
    (output / f"{prefix}backtest_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    pd.DataFrame(trades).to_csv(output / f"{prefix}backtest_trades.csv", index=False)
    from repository import store_backtest
    store_backtest(summary, trades, db_path=output / "scanner.sqlite3")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--weeks", type=int, default=52)
    parser.add_argument("--capital", type=float, default=100_000)
    parser.add_argument("--charges-bps", type=float, default=DEFAULT_CHARGES_BPS)
    parser.add_argument("--slippage-bps", type=float, default=DEFAULT_SLIPPAGE_BPS)
    parser.add_argument("--limit", type=int, default=0, help="Restrict universe for a quick code check")
    parser.add_argument("--output-dir", type=Path, default=Path("output"))
    parser.add_argument("--mode", choices=("single", "basket", "equal_capital", "optimized", "risk_weighted", "diversified", "regime_filtered"), default="single")
    parser.add_argument("--allocation-pct", type=float, default=20)
    parser.add_argument("--max-positions", type=int, default=5)
    parser.add_argument("--minimum-score", type=float, default=95)
    parser.add_argument("--portfolio-risk-pct", type=float, default=1)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    symbols = constituent_frame()["Symbol"].dropna().astype(str).str.strip().unique().tolist()
    if args.limit:
        symbols = symbols[:args.limit]
    summary, trades = run_backtest(symbols, args.weeks, args.capital,
                                   args.charges_bps, args.slippage_bps, args.mode,
                                   args.allocation_pct, args.max_positions, args.minimum_score,
                                   args.portfolio_risk_pct)
    save_backtest(summary, trades, args.output_dir)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
