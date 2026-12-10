"""Local FastAPI dashboard for the NSE weekly bullish shortlist."""

from __future__ import annotations

import json
import threading
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

import pandas as pd
import yfinance as yf
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from pydantic import BaseModel, Field

from backtest import run_backtest, save_backtest
from screener import clean_history, constituent_frame, run, save_results, scan_file_lock
from repository import (initialize, weekly_comparison, weekly_review_archive, signal_accuracy_report, strategy_analytics, stock_history_summary,
                        get_settings, save_settings, add_trade, close_trade, trades_history,
                        refresh_exit_reviews)
from portfolio_engine import PortfolioConfig, market_regime
from database import connect, rows, use_postgres
from fee_reference import estimate_delivery_fees


BASE = Path(__file__).resolve().parent
OUTPUT = BASE / "output"
SCORES = OUTPUT / "all_scores.csv"
TOP10 = OUTPUT / "weekly_top10.csv"
MARKET = OUTPUT / "market_analysis.json"
BACKTEST = OUTPUT / "backtest_summary.json"
TRADES = OUTPUT / "backtest_trades.csv"
BASKET_BACKTEST = OUTPUT / "basket_backtest_summary.json"
BASKET_TRADES = OUTPUT / "basket_backtest_trades.csv"
OPTIMIZED_BACKTEST = OUTPUT / "optimized_backtest_summary.json"
OPTIMIZED_TRADES = OUTPUT / "optimized_backtest_trades.csv"
COMPARISON_MODES = ("equal_capital", "risk_weighted", "diversified", "regime_filtered")
SCAN_STATUS = OUTPUT / "scan_status.json"
SCAN_ATTEMPT = OUTPUT / "scan_attempt.json"
SCAN_HISTORY = OUTPUT / "scan_history.jsonl"
SIGNALS = OUTPUT / "signals.jsonl"
SIGNAL_OUTCOMES = OUTPUT / "signal_outcomes.jsonl"
WATCHLIST = OUTPUT / "watchlist.json"
SCAN_LOCK = threading.Lock()
BACKTEST_LOCK = threading.Lock()
BACKTEST_STATE = {"status": "idle", "error": None}
SCAN_STATE = {"status": "idle", "processed": 0, "total": 0, "phase": "idle", "error": None}
IST = ZoneInfo("Asia/Kolkata")

app = FastAPI(title="NSE Swing Scanner", docs_url="/api/docs", redoc_url=None)
app.mount("/assets", StaticFiles(directory=BASE / "frontend" / "dist" / "assets"), name="assets")
initialize(OUTPUT)
refresh_exit_reviews(OUTPUT / "scanner.sqlite3")


@app.middleware("http")
async def prevent_cached_api_state(request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


def load_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    try:
        frame = pd.read_csv(path)
    except pd.errors.EmptyDataError:
        return []
    return json.loads(frame.to_json(orient="records"))


def load_json(path: Path) -> dict | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def load_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def data_freshness(data_date: str | None, verified: bool, now: datetime) -> str:
    if not verified:
        return "unverified"
    if not data_date:
        return "stale"
    day = date.fromisoformat(data_date)
    expected = now.date() if now.weekday() < 5 and now.hour >= 16 else now.date() - timedelta(days=1)
    while expected.weekday() >= 5:
        expected -= timedelta(days=1)
    if day < expected:
        return "stale" if (now.date() - day).days > 7 else "awaiting_scan"
    return "last_completed_session"


def dashboard_data() -> dict:
    scores = load_csv(SCORES)
    top10 = load_csv(TOP10)
    if scores:
        data_date = scores[0].get("date")
    else:
        data_date = None
    scanned_at = (datetime.fromtimestamp(SCORES.stat().st_mtime, IST).isoformat()
                  if SCORES.exists() else None)
    quality = load_json(SCAN_STATUS)
    market = load_json(MARKET)
    legacy_coverage = (market or {}).get("breadth", {}).get("coverage", 0)
    verified = bool(quality and quality.get("status") == "complete" and
                    quality.get("sufficient") and quality.get("data_date") == data_date)
    now = datetime.now(IST)
    freshness = data_freshness(data_date, verified, now)
    if not verified and not quality:
        quality = {"status": "unverified_legacy", "successful": legacy_coverage,
                   "attempted": 500, "coverage_pct": round(legacy_coverage / 500 * 100, 2),
                   "failed": None, "missing_candles": None,
                   "source": "Yahoo Finance", "data_date": data_date}
    shortlist_date = top10[0].get("date") if top10 else None
    outcomes = {(row["date"], row["symbol"]): row for row in load_jsonl(SIGNAL_OUTCOMES)}
    signals = [{**row, **outcomes.get((row["date"], row["symbol"]), {})}
               for row in load_jsonl(SIGNALS)]
    comparison = weekly_comparison(OUTPUT / "scanner.sqlite3")
    review_archive = weekly_review_archive(OUTPUT / "scanner.sqlite3", today=now.date())
    analytics = strategy_analytics(OUTPUT / "scanner.sqlite3")
    return {
        "meta": {
            "data_date": data_date,
            "scanned_at": quality.get("scanned_at", scanned_at),
            "verified": verified,
            "freshness": freshness,
            "shortlist_data_date": shortlist_date,
            "shortlist_is_historical": bool(top10 and freshness in ("unverified", "stale", "awaiting_scan")),
            "selection_week": top10[0].get("selection_week") if top10 else None,
            "data_source": "Yahoo Finance (free daily OHLCV)",
            "universe": "Nifty 500",
            "scan_schedule": "Monday–Friday · 5:00 PM IST",
            "holding_days": "3–5 trading days",
        },
        "counts": {
            "scored": len(scores),
            "eligible_today": sum(bool(row.get("eligible")) for row in scores) if freshness == "last_completed_session" else None,
            "weekly_shortlist": len(top10),
            "watchlist": sum(row.get("status") == "Watchlist" for row in scores),
        },
        "top10": top10,
        "scores": scores,
        "market": market,
        "market_regime": market_regime(market),
        "quality": quality,
        "scan": SCAN_STATE.copy(),
        "scan_history": load_jsonl(SCAN_HISTORY)[-20:][::-1],
        "signals": signals[-100:][::-1],
        "watchlist_symbols": load_json(WATCHLIST) or [],
        "backtest": load_json(BACKTEST),
        "basket_backtest": load_json(BASKET_BACKTEST),
        "optimized_backtest": load_json(OPTIMIZED_BACKTEST),
        "comparison_backtests": {mode: load_json(OUTPUT / f"{mode}_backtest_summary.json")
                                 for mode in COMPARISON_MODES},
        "weekly_portfolio": comparison["current"],
        "weekly_comparison": comparison,
        "weekly_review_archive": review_archive,
        "strategy_analytics": analytics,
        "settings": get_settings(OUTPUT / "scanner.sqlite3"),
        "trade_history": trades_history(OUTPUT / "scanner.sqlite3"),
    }


@app.get("/")
def home():
    return FileResponse(BASE / "frontend" / "dist" / "index.html")


@app.get("/static/favicon.svg")
def favicon():
    return FileResponse(BASE / "static" / "favicon.svg", media_type="image/svg+xml")


@app.get("/api/data")
def data():
    return dashboard_data()


@app.get("/api/portfolio")
def portfolio_data():
    return weekly_comparison(OUTPUT / "scanner.sqlite3")["current"]


@app.get("/api/weekly-comparison")
def comparison_data():
    return weekly_comparison(OUTPUT / "scanner.sqlite3")


@app.get("/api/weekly-review")
def weekly_review_data(week: str | None = None):
    if week is not None:
        try:
            date.fromisoformat(week)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="Invalid week date") from exc
    try:
        return weekly_review_archive(OUTPUT / "scanner.sqlite3", week,
                                     datetime.now(IST).date())
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/signal-accuracy")
def signal_accuracy_data():
    return signal_accuracy_report(OUTPUT / "scanner.sqlite3", datetime.now(IST).date())


@app.get("/api/strategy-analytics")
def analytics_data():
    return strategy_analytics(OUTPUT / "scanner.sqlite3")


@app.get("/api/stock-history/{symbol}")
def historical_stock_statistics(symbol: str, as_of: str | None = None):
    if not re.fullmatch(r"[A-Z0-9&.-]{1,20}", symbol.upper()):
        raise HTTPException(status_code=422, detail="Invalid NSE symbol")
    day = as_of or datetime.now(IST).date().isoformat()
    try:
        datetime.fromisoformat(day)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Invalid as_of date") from exc
    return stock_history_summary(symbol.upper(), day, OUTPUT / "scanner.sqlite3")


@app.get("/api/settings")
def settings_data():
    return get_settings(OUTPUT / "scanner.sqlite3")


@app.get("/api/database/status")
def database_status():
    names = ("stock_master", "historical_ohlcv", "scan_runs", "daily_scan_results",
             "weekly_portfolios", "signal_history", "trade_history", "backtest_runs")
    with connect(OUTPUT / "scanner.sqlite3") as db:
        counts = {name: db.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0] for name in names}
        version = db.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0]
        pg = use_postgres(OUTPUT / "scanner.sqlite3")
        database_name = db.execute("SELECT current_database()").fetchone()[0] if pg else "local SQLite"
    return {"engine": "PostgreSQL" if pg else "SQLite", "database": database_name,
            "schema_version": version, "counts": counts}


@app.get("/api/fee-reference")
def fee_reference(entry: float, exit_price: float, quantity: int):
    try:
        return estimate_delivery_fees(entry, exit_price, quantity)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


class PortfolioSettingsRequest(BaseModel):
    capital: float = Field(gt=0)
    max_portfolio_risk_pct: float = Field(gt=0, le=5)
    max_positions: int = Field(ge=1, le=10)
    max_stock_allocation_pct: float = Field(gt=0, le=100)
    max_sector_exposure_pct: float = Field(gt=0, le=100)
    max_sector_positions: int = Field(ge=1, le=10)
    max_correlation: float = Field(ge=0, le=1)
    minimum_score: float = Field(ge=0, le=100)
    maximum_atr_pct: float = Field(gt=0)
    minimum_samples: int = Field(ge=30)
    charges_bps: float = Field(ge=0)
    slippage_bps: float = Field(ge=0)


@app.put("/api/settings")
def update_settings(request: PortfolioSettingsRequest):
    try:
        return save_settings(PortfolioConfig(**request.model_dump()), OUTPUT / "scanner.sqlite3")
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/api/trade-history")
def trade_history_data():
    return trades_history(OUTPUT / "scanner.sqlite3")


class TradeRequest(BaseModel):
    symbol: str
    trade_type: Literal["paper", "manual"]
    entry_date: str
    entry_price: float = Field(gt=0)
    quantity: int = Field(gt=0)
    notes: str | None = None
    stop_price: float | None = Field(default=None, gt=0)
    target_price: float | None = Field(default=None, gt=0)
    signal_week: str | None = None


@app.post("/api/trade-history", status_code=201)
def create_trade(request: TradeRequest):
    symbol = request.symbol.strip().upper()
    if not re.fullmatch(r"[A-Z0-9&.-]{1,20}", symbol):
        raise HTTPException(status_code=422, detail="Invalid NSE symbol")
    try:
        entry_date = date.fromisoformat(request.entry_date)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Invalid entry date") from exc
    if entry_date > datetime.now(IST).date():
        raise HTTPException(status_code=422, detail="Buy date cannot be in the future")
    if (request.stop_price is None) != (request.target_price is None):
        raise HTTPException(status_code=422, detail="Enter both stop-loss and target")
    if request.stop_price is not None and not (request.stop_price < request.entry_price < request.target_price):
        raise HTTPException(status_code=422, detail="For a buy position, stop < actual entry < target is required")
    if request.signal_week:
        try:
            date.fromisoformat(request.signal_week)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="Invalid signal week") from exc
    with connect(OUTPUT / "scanner.sqlite3") as db:
        tracked = db.execute("SELECT 1 FROM historical_ohlcv WHERE symbol=? LIMIT 1", (symbol,)).fetchone()
    if not tracked:
        raise HTTPException(status_code=422, detail="This stock is not in the tracked NSE history; check its symbol")
    return add_trade({**request.model_dump(), "symbol": symbol}, OUTPUT / "scanner.sqlite3")


class TradeCloseRequest(BaseModel):
    exit_date: str
    exit_price: float = Field(gt=0)
    charges: float = Field(default=0, ge=0)
    slippage: float = Field(default=0, ge=0)


@app.post("/api/trade-history/{trade_id}/close")
def finish_trade(trade_id: int, request: TradeCloseRequest):
    try:
        date.fromisoformat(request.exit_date)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Invalid exit date") from exc
    try:
        result = close_trade(trade_id, request.exit_date, request.exit_price, request.charges,
                             request.slippage, OUTPUT / "scanner.sqlite3")
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if not result:
        raise HTTPException(status_code=404, detail="Open trade not found")
    return result


def _scan_worker() -> None:
    def progress(processed, total, phase):
        SCAN_STATE.update(processed=processed, total=total, phase=phase)
    try:
        universe = constituent_frame()
        symbols = universe["Symbol"].dropna().astype(str).str.strip().unique().tolist()
        SCAN_STATE.update(total=len(symbols), phase="downloading")
        industry_map = dict(zip(universe["Symbol"], universe["Industry"]))
        company_map = (dict(zip(universe["Symbol"], universe["Company Name"]))
                       if "Company Name" in universe else {})
        previous_status = load_json(SCAN_STATUS) or {}
        with scan_file_lock(OUTPUT):
            ranked = run(symbols, industry_map=industry_map, company_map=company_map, progress=progress,
                         last_data_date=previous_status.get("data_date") if previous_status.get("status") == "complete" else None)
            if ranked.empty:
                raise RuntimeError("No stocks had enough usable data; previous results were kept")
            save_results(ranked, OUTPUT)
        SCAN_ATTEMPT.write_text(json.dumps({"status": "complete", "attempted_at": datetime.now(IST).isoformat()}), encoding="utf-8")
        SCAN_STATE.update(status="complete", phase="complete")
    except Exception as exc:
        if "No new completed NSE session" in str(exc):
            SCAN_STATE.update(status="skipped", phase="complete", error=str(exc))
            return
        SCAN_STATE.update(status="failed", phase="failed", error=str(exc))
        SCAN_ATTEMPT.write_text(json.dumps({"status": "failed", "error": str(exc),
            "attempted_at": datetime.now(IST).isoformat()}, indent=2), encoding="utf-8")
        with SCAN_HISTORY.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps({"status": "failed", "scanned_at": datetime.now(IST).isoformat(),
                                     "error": str(exc), "processed": SCAN_STATE["processed"]}) + "\n")
    finally:
        SCAN_LOCK.release()


@app.post("/api/scan", status_code=202)
def scan():
    if not SCAN_LOCK.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="A scan is already running")
    SCAN_STATE.update(status="running", processed=0, total=0, phase="loading universe", error=None)
    threading.Thread(target=_scan_worker, daemon=True).start()
    return SCAN_STATE.copy()


@app.get("/api/scan")
def scan_status():
    return SCAN_STATE.copy()


class WatchRequest(BaseModel):
    symbol: str


@app.post("/api/watchlist")
def add_watch(item: WatchRequest):
    symbol = item.symbol.strip().upper()
    if not re.fullmatch(r"[A-Z0-9&.-]{1,20}", symbol):
        raise HTTPException(status_code=422, detail="Invalid NSE symbol")
    symbols = load_json(WATCHLIST) or []
    if symbol not in symbols:
        symbols.append(symbol)
        WATCHLIST.write_text(json.dumps(symbols), encoding="utf-8")
    return {"symbols": symbols}


@app.delete("/api/watchlist/{symbol}")
def remove_watch(symbol: str):
    symbols = [value for value in (load_json(WATCHLIST) or []) if value != symbol.upper()]
    WATCHLIST.write_text(json.dumps(symbols), encoding="utf-8")
    return {"symbols": symbols}


@app.get("/api/chart/{symbol}")
def chart(symbol: str):
    if not re.fullmatch(r"[A-Z0-9&.-]{1,20}", symbol.upper()):
        raise HTTPException(status_code=422, detail="Invalid NSE symbol")
    try:
        quality = load_json(SCAN_STATUS) or {}
        observations = []
        if quality.get("status") == "complete":
            with connect(OUTPUT / "scanner.sqlite3") as db:
                observations = rows(db, """SELECT trading_date,open,high,low,close,volume FROM historical_ohlcv
                  WHERE symbol=? AND trading_date<=? ORDER BY trading_date""",
                  (symbol.upper(), quality.get("data_date")))
        if len(observations) >= 70 and observations[-1]["trading_date"] == quality.get("data_date"):
            frame = pd.DataFrame(observations).set_index("trading_date")
            frame.index = pd.to_datetime(frame.index)
            frame.columns = [column.capitalize() for column in frame.columns]
        else:
            frame = yf.download(f"{symbol.upper()}.NS", period="1y", interval="1d", auto_adjust=True,
                                progress=False, timeout=25)
            if isinstance(frame.columns, pd.MultiIndex):
                frame.columns = frame.columns.get_level_values(0)
            frame = clean_history(frame)
        now = datetime.now(IST)
        if now.weekday() < 5 and now.hour < 16:
            frame = frame[frame.index.date < now.date()]
        if frame.empty:
            raise ValueError("No historical candles")
        close = frame["Close"]
        for period in (20, 50, 200):
            frame[f"ema{period}"] = close.ewm(span=period, adjust=False).mean()
        delta = close.diff()
        gain = delta.clip(lower=0).ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
        loss = (-delta.clip(upper=0)).ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
        frame["rsi"] = 100 - 100 / (1 + gain / loss.replace(0, float("nan")))
        frame["macd"] = close.ewm(span=12, adjust=False).mean() - close.ewm(span=26, adjust=False).mean()
        frame["signal"] = frame["macd"].ewm(span=9, adjust=False).mean()
        frame["date"] = frame.index.strftime("%Y-%m-%d")
        return {"symbol": symbol.upper(), "candles": json.loads(frame.tail(260).to_json(orient="records"))}
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Chart data unavailable: {exc}") from exc


class BacktestRequest(BaseModel):
    capital: float = Field(default=30_000, gt=0)
    weeks: int = Field(default=52, ge=1, le=104)
    charges_bps: float = Field(default=15, ge=0, le=100)
    slippage_bps: float = Field(default=10, ge=0, le=100)
    mode: Literal["single", "basket", "equal_capital", "optimized", "risk_weighted", "diversified", "regime_filtered"] = "single"
    allocation_pct: float = Field(default=20, gt=0, le=100)
    max_positions: int = Field(default=5, ge=1, le=10)
    minimum_score: float = Field(default=95, ge=0, le=100)
    portfolio_risk_pct: float = Field(default=1, gt=0, le=5)


def _backtest_worker(config: BacktestRequest) -> None:
    try:
        symbols = constituent_frame()["Symbol"].dropna().astype(str).str.strip().unique().tolist()
        summary, trades = run_backtest(symbols, config.weeks, config.capital,
                                        config.charges_bps, config.slippage_bps, config.mode,
                                        config.allocation_pct, config.max_positions, config.minimum_score,
                                        config.portfolio_risk_pct)
        save_backtest(summary, trades, OUTPUT)
        BACKTEST_STATE.update(status="complete", error=None)
    except Exception as exc:
        BACKTEST_STATE.update(status="failed", error=str(exc))
    finally:
        BACKTEST_LOCK.release()


@app.get("/api/backtest")
def backtest_status(mode: Literal["single", "basket", "equal_capital", "optimized", "risk_weighted", "diversified", "regime_filtered"] = "single"):
    result_file = (OPTIMIZED_BACKTEST if mode == "optimized" else BASKET_BACKTEST if mode == "basket"
                   else OUTPUT / f"{mode}_backtest_summary.json" if mode in COMPARISON_MODES else BACKTEST)
    return {"status": BACKTEST_STATE["status"], "error": BACKTEST_STATE["error"],
            "result": load_json(result_file)}


@app.post("/api/backtest", status_code=202)
def start_backtest(config: BacktestRequest):
    if config.mode != "single" and config.allocation_pct * config.max_positions > 100:
        raise HTTPException(status_code=422, detail="Basket allocation exceeds 100% of capital")
    if not BACKTEST_LOCK.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="Backtest already running")
    BACKTEST_STATE.update(status="running", error=None)
    threading.Thread(target=_backtest_worker, args=(config,), daemon=True).start()
    return {"status": "running"}


@app.get("/api/download/{kind}")
def download(kind: str):
    files = {"scores": SCORES, "top10": TOP10, "trades": TRADES,
             "basket-trades": BASKET_TRADES, "optimized-trades": OPTIMIZED_TRADES}
    files.update({f"{mode}-trades": OUTPUT / f"{mode}_backtest_trades.csv"
                  for mode in COMPARISON_MODES})
    path = files.get(kind)
    if path is None or not path.exists():
        raise HTTPException(status_code=404, detail="File not available")
    return FileResponse(path, filename=path.name, media_type="text/csv")
