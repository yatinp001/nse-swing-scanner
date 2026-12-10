"""Bridge existing CSV/JSON workflow to immutable SQLite research records."""

from __future__ import annotations

import json
import calendar
from dataclasses import asdict
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from database import DEFAULT_DB, connect, migrate, rows, store_ohlcv, timestamp, upsert_stock
from portfolio_engine import PortfolioConfig, select_portfolio
from portfolio_engine import wilson_interval, trailing_outcomes
from exit_engine import review_position
from signal_review import review_levels


STRATEGY_VERSION = 7


def week_start(data_date: str) -> str:
    day = date.fromisoformat(data_date)
    offset = 7 - day.weekday() if day.weekday() >= 4 else -day.weekday()
    return (day + timedelta(days=offset)).isoformat()


def next_weekday(data_date: str) -> str:
    day = date.fromisoformat(data_date) + timedelta(days=1)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return day.isoformat()


def _json(value) -> str:
    return json.dumps(value, default=lambda obj: obj.item() if hasattr(obj, "item") else str(obj))


def initialize(output_dir: Path, db_path: Path = DEFAULT_DB) -> None:
    migrate(db_path)
    with connect(db_path) as db:
        if db.execute("SELECT 1 FROM app_settings WHERE key='legacy_import_complete'").fetchone():
            return
        # Existing files are imported as unverified archive records, never labelled as a new scan.
        scores_path = output_dir / "all_scores.csv"
        top_path = output_dir / "weekly_top10.csv"
        if scores_path.exists():
            try:
                scores = pd.read_csv(scores_path)
            except pd.errors.EmptyDataError:
                scores = pd.DataFrame()
            if not scores.empty:
                day = str(scores.iloc[0]["date"])
                db.execute("""INSERT OR IGNORE INTO scan_runs(scan_timestamp,trading_date,source,strategy_version,status,attempted,successful,coverage_pct)
                    VALUES(?,?,?,?,?,?,?,?)""", (timestamp(), day, "legacy files", 1, "unverified_legacy", None, len(scores), None))
                scan_id = db.execute("SELECT id FROM scan_runs WHERE trading_date=? AND source='legacy files' AND strategy_version=1", (day,)).fetchone()[0]
                for row in scores.to_dict(orient="records"):
                    upsert_stock(db, row["symbol"])
                    db.execute("""INSERT OR IGNORE INTO daily_scan_results(scan_id,symbol,trading_date,score,eligible,quality_status,payload_json)
                      VALUES(?,?,?,?,?,?,?)""", (scan_id, row["symbol"], day, row.get("score"), int(bool(row.get("eligible"))),
                                                   "unverified_legacy", _json(row)))
        if top_path.exists():
            try:
                top = pd.read_csv(top_path)
            except pd.errors.EmptyDataError:
                top = pd.DataFrame()
            if not top.empty:
                week = str(top.iloc[0]["selection_week"])
                db.execute("""INSERT OR IGNORE INTO weekly_portfolios(week_start,week_end,created_at,strategy_version,
                  capital,allocated_capital,planned_risk,selected_count,classification,status,diagnostics_json)
                  VALUES(?,?,?,?,?,?,?,?,?,?,?)""", (week, (date.fromisoformat(week) + timedelta(days=4)).isoformat(),
                     timestamp(), 1, 30_000, 0, 0, len(top), "UNVERIFIED LEGACY", "historical_unverified",
                     _json({"source": "weekly_top10.csv", "original_rows": len(top)})))
                portfolio_id = db.execute("SELECT id FROM weekly_portfolios WHERE week_start=? AND strategy_version=1", (week,)).fetchone()[0]
                for rank, row in enumerate(top.to_dict(orient="records"), start=1):
                    upsert_stock(db, row["symbol"])
                    db.execute("""INSERT OR IGNORE INTO portfolio_positions(portfolio_id,symbol,rank,score,entry_reference,
                      stop,target1,target2,quantity,investment,weight_pct,planned_risk,status,diagnostics_json)
                      VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (portfolio_id, row["symbol"], rank, float(row["score"]),
                        float(row["close"]), float(row["stop"]), row.get("target_1r"), row.get("target_2r"),
                        0, 0, 0, 0, "unverified_legacy", _json(row)))
        for name in ("backtest_summary.json", "basket_backtest_summary.json"):
            path = output_dir / name
            if path.exists():
                try:
                    trades_path = output_dir / name.replace("summary.json", "trades.csv")
                    trades = pd.read_csv(trades_path).to_dict(orient="records") if trades_path.exists() else []
                    store_backtest(json.loads(path.read_text(encoding="utf-8")), trades, db=db)
                except (ValueError, KeyError):
                    pass
        db.execute("INSERT INTO app_settings(key,value_json,updated_at) VALUES('legacy_import_complete','true',?)", (timestamp(),))


def get_settings(db_path: Path = DEFAULT_DB) -> dict:
    migrate(db_path)
    with connect(db_path) as db:
        record = db.execute("SELECT value_json FROM app_settings WHERE key='portfolio_config'").fetchone()
    return json.loads(record[0]) if record else {"strategy_version": STRATEGY_VERSION,
        "config": asdict(PortfolioConfig()), "status": "default_research_configuration"}


def save_settings(config: PortfolioConfig, db_path: Path = DEFAULT_DB) -> dict:
    config.validate()
    migrate(db_path)
    with connect(db_path) as db:
        parent = get_settings(db_path)["strategy_version"]
        version = max(STRATEGY_VERSION, db.execute("SELECT COALESCE(MAX(id),0) FROM strategy_versions").fetchone()[0]) + 1
        db.execute("UPDATE strategy_versions SET active=0")
        db.execute("INSERT INTO strategy_versions(id,name,config_json,effective_at,active,parent_version) VALUES(?,?,?,?,1,?)",
                   (version, "User-approved portfolio configuration", _json(asdict(config)), timestamp(), parent))
        value = {"strategy_version": version, "config": asdict(config), "status": "active_for_next_verified_scan"}
        db.execute("""INSERT INTO app_settings(key,value_json,updated_at) VALUES('portfolio_config',?,?)
          ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json,updated_at=excluded.updated_at""",
          (_json(value), timestamp()))
    return value


def add_trade(trade: dict, db_path: Path = DEFAULT_DB) -> dict:
    migrate(db_path)
    with connect(db_path) as db:
        upsert_stock(db, trade["symbol"])
        cursor = db.execute("""INSERT INTO trade_history(symbol,trade_type,entry_date,exit_date,entry_price,
          exit_price,quantity,charges,slippage,gross_pnl,net_pnl,status,notes,created_at,
          stop_price,target_price,signal_week)
          VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (trade["symbol"], trade["trade_type"], trade["entry_date"],
          trade.get("exit_date"), trade["entry_price"], trade.get("exit_price"), trade["quantity"],
          trade.get("charges", 0), trade.get("slippage", 0), trade.get("gross_pnl"), trade.get("net_pnl"),
          trade.get("status", "open"), trade.get("notes"), timestamp(), trade.get("stop_price"),
          trade.get("target_price"), trade.get("signal_week")))
        item = dict(db.execute("SELECT * FROM trade_history WHERE id=?", (cursor.lastrowid,)).fetchone())
    refresh_exit_reviews(db_path)
    return item


def close_trade(trade_id: int, exit_date: str, exit_price: float,
                charges: float, slippage: float, db_path: Path = DEFAULT_DB) -> dict | None:
    migrate(db_path)
    with connect(db_path) as db:
        row = db.execute("SELECT * FROM trade_history WHERE id=? AND status='open'", (trade_id,)).fetchone()
        if not row:
            return None
        if exit_date < row["entry_date"]:
            raise ValueError("Exit date cannot precede entry date")
        gross = (exit_price - row["entry_price"]) * row["quantity"]
        net = gross - charges - slippage
        db.execute("""UPDATE trade_history SET exit_date=?,exit_price=?,charges=?,slippage=?,
          gross_pnl=?,net_pnl=?,status='closed' WHERE id=?""",
          (exit_date, exit_price, charges, slippage, round(gross, 2), round(net, 2), trade_id))
        return dict(db.execute("SELECT * FROM trade_history WHERE id=?", (trade_id,)).fetchone())


def trades_history(db_path: Path = DEFAULT_DB) -> list[dict]:
    migrate(db_path)
    with connect(db_path) as db:
        return rows(db, """SELECT t.*,r.action AS latest_action,r.reason AS latest_reason,
          r.trading_date AS review_date,r.reference_close AS review_close
          FROM trade_history t LEFT JOIN trade_exit_reviews r ON r.trade_id=t.id
          AND r.trading_date=(SELECT MAX(x.trading_date) FROM trade_exit_reviews x WHERE x.trade_id=t.id)
          ORDER BY t.entry_date DESC,t.id DESC""")


def refresh_exit_reviews(db_path: Path = DEFAULT_DB) -> int:
    """Persist one immutable end-of-day review per open trade and scan date."""
    migrate(db_path)
    count = 0
    with connect(db_path) as db:
        scan = db.execute("""SELECT id,trading_date,scan_timestamp FROM scan_runs
          WHERE status='verified' ORDER BY trading_date DESC,id DESC LIMIT 1""").fetchone()
        if not scan:
            return 0
        for trade in rows(db, "SELECT * FROM trade_history WHERE status='open'"):
            if db.execute("SELECT 1 FROM trade_exit_reviews WHERE trade_id=? AND trading_date=?",
                          (trade["id"], scan["trading_date"])).fetchone():
                continue
            observation = db.execute("""SELECT payload_json FROM daily_scan_results
              WHERE scan_id=? AND symbol=?""", (scan["id"], trade["symbol"])).fetchone()
            candle = json.loads(observation[0]) if observation else None
            sessions = db.execute("""SELECT COUNT(*) FROM historical_ohlcv
              WHERE symbol=? AND trading_date>? AND trading_date<=?""",
              (trade["symbol"], trade["entry_date"], scan["trading_date"])).fetchone()[0]
            review = review_position(trade, candle, scan["trading_date"], sessions)
            previous = db.execute("""SELECT action,reason,trading_date FROM trade_exit_reviews
              WHERE trade_id=? AND trading_date<? ORDER BY trading_date DESC LIMIT 1""",
              (trade["id"], scan["trading_date"])).fetchone()
            if previous and previous["action"] in ("EXIT_ALERT", "CHECK_EXECUTION"):
                review["action"] = previous["action"]
                review["reason"] = (f"Open alert from {previous['trading_date']}: {previous['reason']}")
            inserted = db.execute("""INSERT OR IGNORE INTO trade_exit_reviews
              (trade_id,trading_date,scan_id,action,reason,reference_close,score,source_timestamp,created_at)
              VALUES(?,?,?,?,?,?,?,?,?)""", (trade["id"], scan["trading_date"], scan["id"],
              review["action"], review["reason"], review["reference_close"], review["score"],
              scan["scan_timestamp"], timestamp()))
            count += inserted.rowcount
    return count


def persist_scan(ranked: pd.DataFrame, output_dir: Path, config: PortfolioConfig | None = None,
                 db_path: Path = DEFAULT_DB) -> dict:
    initialize(output_dir, db_path)
    settings = get_settings(db_path)
    config = config or PortfolioConfig(**settings["config"])
    strategy_version = settings["strategy_version"]
    quality = ranked.attrs["scan_quality"]
    market = ranked.attrs["market_analysis"]
    histories = ranked.attrs.get("histories", {})
    validation_path = output_dir / "basket_backtest_summary.json"
    validation = json.loads(validation_path.read_text(encoding="utf-8")) if validation_path.exists() else {}
    validated = bool(validation.get("independent_out_of_sample_validated") is True and
                     validation.get("metrics", {}).get("profit_factor", 0) > 1 and
                     validation.get("validation", {}).get("net_return_pct", 0) > 0 and
                     validation.get("metrics", {}).get("total_trades", 0) >= 30)
    portfolio = select_portfolio(ranked, histories, market, config, validated)
    day = quality["data_date"]
    with connect(db_path) as db:
        db.execute("""INSERT OR IGNORE INTO strategy_versions(id,name,config_json,effective_at,active,parent_version)
          VALUES(?,?,?,?,1,?)""", (strategy_version, "Constrained portfolio research", _json(asdict(config)), timestamp(),
                                   strategy_version - 1))
        db.execute("""INSERT OR IGNORE INTO scan_runs(scan_timestamp,trading_date,source,strategy_version,status,
          attempted,successful,coverage_pct) VALUES(?,?,?,?,?,?,?,?)""", (timestamp(), day, quality["source"],
          strategy_version, "verified", quality["attempted"], quality["successful"], quality["coverage_pct"]))
        scan_id = db.execute("SELECT id FROM scan_runs WHERE trading_date=? AND source=? AND strategy_version=?",
                             (day, quality["source"], strategy_version)).fetchone()[0]
        for row in ranked.to_dict(orient="records"):
            upsert_stock(db, row["symbol"], row.get("company"), row.get("industry"), row.get("industry"))
            db.execute("""INSERT OR IGNORE INTO daily_scan_results(scan_id,symbol,trading_date,score,trend_score,
              rsi_score,volume_score,breakout_score,relative_score,macd_score,entry_low,entry_high,stop,
              target1,target2,risk_reward,eligible,rejection_reason,quality_status,payload_json)
              VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (scan_id, row["symbol"], day, row["score"],
              row.get("trend_points"), row.get("rsi_points"), row.get("volume_points"), row.get("breakout_points"),
              row.get("relative_points"), row.get("macd_points"), row.get("entry_zone_low"),
              row.get("entry_zone_high"), row.get("stop"), row.get("target_1r"), row.get("target_2r"),
              2 if row.get("risk_ok") else None, int(bool(row["eligible"])),
              None if row["eligible"] else row.get("status"), "verified", _json(row)))
            if row["eligible"]:
                db.execute("""INSERT OR IGNORE INTO signal_history(symbol,signal_timestamp,trading_date,strategy_version,
                  original_score,original_indicators_json,original_entry,original_stop,original_target1,
                  original_target2,source,original_json) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                  (row["symbol"], timestamp(), day, strategy_version, row["score"],
                   _json({key: row.get(key) for key in ("rsi14","ema20","ema50","volume_x","macd")}),
                   row["close"], row["stop"], row["target_1r"], row["target_2r"], quality["source"], _json(row)))
        store_ohlcv(db, histories, quality["source"])
        indices = market.get("indices", {})
        breadth = market.get("breadth", {})
        db.execute("""INSERT OR IGNORE INTO market_snapshots(trading_date,scan_id,nifty50_json,bank_nifty_json,
          midcap_json,advances,declines,unchanged,breadth_pct,sectors_json,regime,coverage_pct,created_at)
          VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""", (day, scan_id, _json(indices.get("Nifty 50")),
          _json(indices.get("Bank Nifty")), _json(indices.get("Nifty Midcap 50")),
          breadth.get("advances"), breadth.get("declines"), breadth.get("unchanged"), breadth.get("advance_pct"),
          _json(market.get("sectors", [])), portfolio["market_regime"]["name"], breadth.get("coverage_pct"), timestamp()))
        db.execute("""INSERT OR IGNORE INTO market_snapshot_versions(scan_id,trading_date,snapshot_json,
          regime,created_at) VALUES(?,?,?,?,?)""", (scan_id, day, _json(market),
          portfolio["market_regime"]["name"], timestamp()))
        for symbol in quality.get("failed_symbols", []):
            db.execute("""INSERT INTO data_quality_logs(symbol,source,fetch_timestamp,trading_date,error_type,
              missing_records,stale_status,retry_status,details_json) VALUES(?,?,?,?,?,?,?,?,?)""",
              (symbol, quality["source"], timestamp(), day, "missing_or_stale", None, "unknown", "retried",
               _json({"scan_id": scan_id})))
        week = week_start(day)
        db.execute("""INSERT OR IGNORE INTO weekly_portfolios(week_start,week_end,created_at,strategy_version,
          scan_id,capital,allocated_capital,planned_risk,market_regime,selected_count,classification,
          expected_return_pct,expected_downside_pct,status,diagnostics_json)
          VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (week, (date.fromisoformat(week) + timedelta(days=4)).isoformat(),
          timestamp(), strategy_version, scan_id, config.capital, portfolio["allocated_capital"],
          portfolio["planned_risk"], portfolio["market_regime"]["name"], len(portfolio["positions"]),
          portfolio["classification"], portfolio["expected_return_pct"], portfolio["expected_downside_pct"],
          "research" if portfolio["positions"] else "no_trade", _json({key: value for key, value in portfolio.items() if key != "positions"})))
        portfolio_id = db.execute("SELECT id FROM weekly_portfolios WHERE week_start=? AND strategy_version=?",
                                  (week, strategy_version)).fetchone()[0]
        for item in portfolio["positions"]:
            db.execute("""INSERT OR IGNORE INTO portfolio_positions(portfolio_id,symbol,rank,score,entry_reference,
              stop,target1,target2,quantity,investment,weight_pct,planned_risk,sector,expected_return_pct,
              expected_downside_pct,status,diagnostics_json) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
              (portfolio_id, item["symbol"], item["rank"], item["score"], item["entry"], item["stop"],
               item["target1"], item["target2"], item["quantity"], item["investment"], item["weight_pct"],
               item["planned_risk"], item["sector"], item["expected_return_pct"],
               item["expected_downside_pct"], "planned", _json(item)))
    update_matured_portfolio_outcomes(db_path)
    refresh_exit_reviews(db_path)
    return portfolio


def store_backtest(summary: dict, trades: list[dict] | None = None, db=None, db_path: Path = DEFAULT_DB) -> None:
    if db is None:
        migrate(db_path)
        with connect(db_path) as connection:
            store_backtest(summary, trades, db=connection)
        return
    period = summary.get("range", {})
    cursor = db.execute("""INSERT INTO backtest_runs(run_timestamp,strategy_version,mode,start_date,end_date,
      initial_capital,configuration_json,metrics_json,benchmark_return_pct,summary_json)
      VALUES(?,?,?,?,?,?,?,?,?,?)""", (timestamp(), summary.get("strategy_version", 1),
      summary.get("mode", "single"), period.get("first_signal"), period.get("last_signal"),
      summary.get("assumptions", {}).get("initial_capital"), _json(summary.get("assumptions", {})),
      _json(summary.get("metrics", {})), summary.get("benchmark_return_pct"), _json(summary)))
    run_id = cursor.lastrowid
    for trade in trades or []:
        db.execute("""INSERT OR IGNORE INTO backtest_trades(run_id,symbol,signal_date,signal_score,entry_date,
          exit_date,entry,exit,quantity,net_pnl,gross_pnl,charges,net_return_pct,exit_reason,payload_json)
          VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (run_id, trade["symbol"], trade["signal_date"],
          trade.get("signal_score"), trade.get("entry_date"), trade.get("exit_date"), trade.get("entry"),
          trade.get("exit"), trade.get("quantity"), trade.get("net_pnl"), trade.get("gross_pnl"),
          trade.get("charges"), trade.get("net_return_pct"), trade.get("exit_reason"), _json(trade)))


def latest_portfolios(db_path: Path = DEFAULT_DB, limit: int = 2,
                      through_week: str | None = None) -> list[dict]:
    migrate(db_path)
    with connect(db_path) as db:
        all_rows = rows(db, "SELECT * FROM weekly_portfolios WHERE week_start<=? ORDER BY week_start DESC,strategy_version DESC",
                        (through_week,)) if through_week else rows(
            db, "SELECT * FROM weekly_portfolios ORDER BY week_start DESC,strategy_version DESC")
        portfolios = []
        seen_weeks = set()
        for item in all_rows:
            if item["week_start"] not in seen_weeks:
                portfolios.append(item)
                seen_weeks.add(item["week_start"])
            if len(portfolios) >= limit:
                break
        for portfolio in portfolios:
            portfolio["diagnostics"] = json.loads(portfolio["diagnostics_json"])
            portfolio["positions"] = rows(db, "SELECT * FROM portfolio_positions WHERE portfolio_id=? ORDER BY rank",
                                          (portfolio["id"],))
            source_scan = db.execute("SELECT trading_date,scan_timestamp FROM scan_runs WHERE id=?",
                                     (portfolio["scan_id"],)).fetchone() if portfolio["scan_id"] else None
            available_date = max(source_scan["trading_date"], source_scan["scan_timestamp"][:10]) if source_scan else None
            shortlist_rows = (rows(db, """SELECT symbol,trading_date,score,entry_low,entry_high,stop,target1,target2,payload_json
              FROM daily_scan_results WHERE scan_id=? AND eligible=1 AND score>=80
              ORDER BY score DESC,symbol LIMIT 10""", (portfolio["scan_id"],)) if portfolio["scan_id"] else [])
            portfolio["shortlist"] = []
            for row in shortlist_rows:
                original = json.loads(row["payload_json"])
                reference = original.get("close")
                observations = rows(db, """SELECT trading_date,open,high,low,close FROM historical_ohlcv
                  WHERE symbol=? AND trading_date>? AND quality_status='adjusted_ohlcv'
                  ORDER BY trading_date LIMIT 5""", (row["symbol"],
                  max(row["trading_date"], available_date) if available_date else row["trading_date"]))
                latest = observations[-1] if observations else None
                highest = max(observations, key=lambda candle: candle["high"]) if observations else None
                level_review = review_levels(row["stop"], row["target1"], row["target2"], observations)
                portfolio["shortlist"].append({
                    "symbol": row["symbol"], "score": row["score"], "signal_date": row["trading_date"],
                    "scan_available_at": source_scan["scan_timestamp"] if source_scan else None,
                    "entry_reference": reference, "entry_low": row["entry_low"],
                    "entry_high": row["entry_high"], "stop": row["stop"],
                    "target1": row["target1"], "target2": row["target2"],
                    "sector": original.get("industry"), "observed_sessions": len(observations),
                    "latest_observed_date": latest["trading_date"] if latest else None,
                    "latest_observed_close": latest["close"] if latest else None,
                    "highest_observed_high": highest["high"] if highest else None,
                    "highest_observed_date": highest["trading_date"] if highest else None,
                    "observed_return_pct": (round((latest["close"] / float(reference) - 1) * 100, 2)
                        if latest and reference and float(reference) > 0 else None),
                    "movement_status": "complete" if len(observations) == 5 else "pending",
                    "level_review": level_review,
                })
            portfolio["shortlist_count"] = len(portfolio["shortlist"])
            portfolio["shortlist_average_score"] = (round(sum(item["score"] for item in portfolio["shortlist"])
                / portfolio["shortlist_count"], 2) if portfolio["shortlist_count"] else None)
            portfolio["shortlist_score_95_count"] = sum(item["score"] >= 95 for item in portfolio["shortlist"])
            high_score = [item["level_review"] for item in portfolio["shortlist"] if item["score"] >= 95]
            portfolio["score_95_outcomes"] = {
                "total": len(high_score),
                "hit_1r": sum(item["hit_1r"] for item in high_score),
                "hit_2r": sum(item["hit_2r"] for item in high_score),
                "hit_stop": sum(item["hit_stop"] for item in high_score),
                "ambiguous": sum(item["status"] == "AMBIGUOUS_SAME_CANDLE" for item in high_score),
                "pending": sum(item["status"] in ("PENDING", "TARGET_1R_PENDING") for item in high_score),
                "no_level_hit": sum(item["status"] == "NO_LEVEL_HIT" for item in high_score),
                "levels_unavailable": sum(item["status"] == "LEVELS_UNAVAILABLE" for item in high_score),
            }
            signal_day = available_date
            for item in portfolio["positions"]:
                matching = next((stock for stock in portfolio["shortlist"] if stock["symbol"] == item["symbol"]), None)
                if matching:
                    item["level_review"] = matching["level_review"]
                else:
                    candles = rows(db, """SELECT trading_date,open,high,low,close FROM historical_ohlcv
                      WHERE symbol=? AND trading_date>? AND quality_status='adjusted_ohlcv'
                      ORDER BY trading_date LIMIT 5""", (item["symbol"], signal_day)) if signal_day else []
                    item["level_review"] = review_levels(item["stop"], item["target1"], item["target2"], candles)
                item["outcome"] = rows(db, "SELECT * FROM portfolio_outcomes WHERE portfolio_id=? AND symbol=?",
                                       (portfolio["id"], item["symbol"]))
            finished = [item["outcome"][0] for item in portfolio["positions"] if item["outcome"]]
            portfolio["outcome_status"] = ("complete" if portfolio["positions"] and
                len(finished) == len(portfolio["positions"]) else "pending")
            portfolio["simulated_net_pnl"] = (round(sum(item["realized_net_pnl"] for item in finished), 2)
                if portfolio["outcome_status"] == "complete" else None)
            portfolio["simulated_net_return_pct"] = (round(portfolio["simulated_net_pnl"] /
                portfolio["capital"] * 100, 2) if portfolio["outcome_status"] == "complete" else None)
            scores = [position["score"] for position in portfolio["positions"]]
            portfolio["average_score"] = round(sum(scores) / len(scores), 2) if scores else None
            portfolio["score_95_count"] = sum(score >= 95 for score in scores)
            portfolio["winning_positions"] = (sum(item["realized_net_pnl"] > 0 for item in finished)
                if portfolio["outcome_status"] == "complete" else None)
            portfolio["losing_positions"] = (sum(item["realized_net_pnl"] < 0 for item in finished)
                if portfolio["outcome_status"] == "complete" else None)
            portfolio["sector_allocation"] = {}
            for position in portfolio["positions"]:
                sector = position["sector"] or "Unclassified"
                portfolio["sector_allocation"][sector] = round(
                    portfolio["sector_allocation"].get(sector, 0) + position["weight_pct"], 2)
        return portfolios


def weekly_comparison(db_path: Path = DEFAULT_DB) -> dict:
    portfolios = latest_portfolios(db_path, 2)
    current = portfolios[0] if portfolios else None
    previous = portfolios[1] if len(portfolios) > 1 else None
    current_symbols = {item["symbol"] for item in current["shortlist"]} if current else set()
    previous_symbols = {item["symbol"] for item in previous["shortlist"]} if previous else set()
    score_changes = ({item["symbol"]: round(item["score"] - next(
        old["score"] for old in previous["shortlist"] if old["symbol"] == item["symbol"]), 2)
        for item in current["shortlist"] if item["symbol"] in previous_symbols}
        if current and previous else {})
    return {"current": current, "previous": previous,
            "repeated": sorted(current_symbols & previous_symbols),
            "new": sorted(current_symbols - previous_symbols),
            "removed": sorted(previous_symbols - current_symbols),
            "score_changes": score_changes,
            "status": "available" if current and previous else "INSUFFICIENT HISTORICAL DATA"}


def weekly_review_archive(db_path: Path = DEFAULT_DB, selected_week: str | None = None,
                          today: date | None = None) -> dict:
    """Review a saved weekly decision; daily scans remain separate immutable evidence."""
    today = today or date.today()
    this_monday = today - timedelta(days=today.weekday())
    # Six calendar months, inclusive of a week that starts a few days earlier.
    month = today.month - 6
    year = today.year
    if month <= 0:
        month += 12
        year -= 1
    cutoff = date(year, month, min(today.day, calendar.monthrange(year, month)[1]))
    cutoff_monday = cutoff - timedelta(days=cutoff.weekday())
    migrate(db_path)
    with connect(db_path) as db:
        weeks = [row["week_start"] for row in rows(db, """SELECT DISTINCT week_start FROM weekly_portfolios
          WHERE week_start>=? AND week_start<=? ORDER BY week_start DESC""",
          (cutoff_monday.isoformat(), this_monday.isoformat()))]
    previous_week = (this_monday - timedelta(days=7)).isoformat()
    default_week = next((week for week in weeks if week <= previous_week), weeks[0] if weeks else None)
    chosen = selected_week or default_week
    if chosen and chosen not in weeks:
        raise ValueError("No saved weekly snapshot for the selected week in the last six months")
    portfolio = latest_portfolios(db_path, 1, chosen)[0] if chosen else None
    if portfolio and portfolio["week_start"] != chosen:
        portfolio = None
    previous = latest_portfolios(db_path, 1, (date.fromisoformat(chosen) - timedelta(days=7)).isoformat()) if chosen else []
    previous = previous[0] if previous else None
    scan_dates = []
    daily_95_signals = []
    if chosen and portfolio:
        first_scan_day = (date.fromisoformat(chosen) - timedelta(days=3)).isoformat()
        last_scan_day = (date.fromisoformat(chosen) + timedelta(days=3)).isoformat()
        with connect(db_path) as db:
            scan_dates = [row["trading_date"] for row in rows(db, """SELECT DISTINCT trading_date FROM scan_runs
              WHERE trading_date>=? AND trading_date<=? AND strategy_version=? AND status='verified'
              ORDER BY trading_date""", (first_scan_day, last_scan_day, portfolio["strategy_version"]))]
            signal_rows = rows(db, """SELECT s.trading_date,s.scan_timestamp,r.symbol,r.score,r.eligible,
              r.rejection_reason,r.entry_low,r.entry_high,r.stop,r.target1,r.target2,r.payload_json
              FROM daily_scan_results r JOIN scan_runs s ON s.id=r.scan_id
              WHERE s.trading_date>=? AND s.trading_date<=? AND s.strategy_version=?
                AND s.status='verified' AND r.quality_status='verified' AND r.score>=95
              ORDER BY s.trading_date,r.score DESC,r.symbol""",
              (first_scan_day, last_scan_day, portfolio["strategy_version"]))
            approved_symbols = {position["symbol"] for position in portfolio["positions"]}
            first_by_symbol = {}
            for row in signal_rows:
                first_by_symbol.setdefault(row["symbol"], row["trading_date"])
                available_date = max(row["trading_date"], row["scan_timestamp"][:10])
                next_candle = db.execute("""SELECT trading_date FROM historical_ohlcv
                  WHERE symbol=? AND trading_date>? AND quality_status='adjusted_ohlcv'
                  ORDER BY trading_date LIMIT 1""", (row["symbol"], available_date)).fetchone()
                tentative = next_weekday(available_date)
                entry_day = next_candle["trading_date"] if next_candle else (tentative if tentative >= today.isoformat() else None)
                observations = rows(db, """SELECT trading_date,open,high,low,close FROM historical_ohlcv
                  WHERE symbol=? AND trading_date>? AND quality_status='adjusted_ohlcv'
                  ORDER BY trading_date LIMIT 5""", (row["symbol"], available_date))
                highest = max(observations, key=lambda candle: candle["high"]) if observations else None
                level_review = review_levels(row["stop"], row["target1"], row["target2"], observations)
                if level_review["status"] in ("PENDING", "TARGET_1R_PENDING"):
                    verified_sessions = db.execute("""SELECT COUNT(DISTINCT trading_date) FROM market_snapshot_versions
                      WHERE trading_date>? AND trading_date<=?""", (available_date, today.isoformat())).fetchone()[0]
                    if verified_sessions >= 5:
                        level_review["status"] = "DATA_GAP"
                    elif (today - date.fromisoformat(available_date)).days >= 15:
                        level_review["status"] = "STALE_DATA"
                daily_95_signals.append({
                    **{key: value for key, value in row.items() if key != "payload_json"},
                    "entry_reference": json.loads(row["payload_json"]).get("close"),
                    "first_95_date_this_week": first_by_symbol[row["symbol"]],
                    "entry_review_date": entry_day,
                    "entry_date_basis": "observed_session" if next_candle else
                        ("tentative_weekday" if entry_day else "unverified"),
                    "approved_for_week": row["symbol"] in approved_symbols,
                    "level_review": level_review,
                    "highest_observed_high": highest["high"] if highest else None,
                    "highest_observed_date": highest["trading_date"] if highest else None,
                })
    daily_reviews = [signal["level_review"] for signal in daily_95_signals]
    daily_95_outcomes = {
        "total": len(daily_reviews),
        "eligible": sum(bool(signal["eligible"]) for signal in daily_95_signals),
        "hit_1r": sum(item["hit_1r"] for item in daily_reviews),
        "hit_2r": sum(item["hit_2r"] for item in daily_reviews),
        "hit_stop": sum(item["hit_stop"] for item in daily_reviews),
        "ambiguous": sum(item["status"] == "AMBIGUOUS_SAME_CANDLE" for item in daily_reviews),
        "pending": sum(item["status"] in ("PENDING", "TARGET_1R_PENDING") for item in daily_reviews),
        "data_gap": sum(item["status"] == "DATA_GAP" for item in daily_reviews),
        "stale_data": sum(item["status"] == "STALE_DATA" for item in daily_reviews),
        "no_level_hit": sum(item["status"] == "NO_LEVEL_HIT" for item in daily_reviews),
        "levels_unavailable": sum(item["status"] == "LEVELS_UNAVAILABLE" for item in daily_reviews),
    }
    approved = portfolio["positions"] if portfolio else []
    passed = sum(position["level_review"]["hit_1r"] for position in approved)
    failed = sum(position["level_review"]["status"] == "STOP_FIRST" for position in approved)
    unresolved = len(approved) - passed - failed
    return {"weeks": weeks, "selected_week": chosen, "default_week": default_week,
            "current_week_start": this_monday.isoformat(),
            "is_current_week": chosen == this_monday.isoformat(),
            "scan_dates": scan_dates,
            "daily_95_signals": daily_95_signals,
            "daily_95_outcomes": daily_95_outcomes,
            "portfolio": portfolio,
            "previous_summary": {"week_start": previous["week_start"],
                                 "approved_count": previous["selected_count"],
                                 "candidate_count": previous["shortlist_count"]} if previous else None,
            "approved_outcomes": {"total": len(approved), "reached_1r": passed,
                                  "stop_before_1r": failed, "pending_or_other": unresolved},
            "review_basis": "Saved approved positions only; reference levels checked on up to five later completed daily candles"}


def signal_accuracy_report(db_path: Path = DEFAULT_DB, today: date | None = None) -> dict:
    """Point-in-time level audit: one first 95+ signal per stock and selection week."""
    today = today or date.today()
    archive = weekly_review_archive(db_path, today=today)
    signals = []
    for week in archive["weeks"]:
        review = weekly_review_archive(db_path, selected_week=week, today=today)
        first_by_symbol = {}
        for signal in review["daily_95_signals"]:
            first_by_symbol.setdefault(signal["symbol"], signal)
        for signal in first_by_symbol.values():
            result = signal["level_review"]
            signals.append({"week_start": week, "symbol": signal["symbol"],
                "score": signal["score"], "signal_date": signal["trading_date"],
                "scan_timestamp": signal["scan_timestamp"],
                "eligible": bool(signal["eligible"]),
                "approved_for_week": bool(signal["approved_for_week"]),
                "entry_reference": signal["entry_reference"], "stop": signal["stop"],
                "target1": signal["target1"], "target2": signal["target2"],
                "status": result["status"], "observed_sessions": result["observed_sessions"],
                "hit_1r": result["hit_1r"], "hit_2r": result["hit_2r"],
                "hit_stop": result["hit_stop"], "hit_1r_date": result["hit_1r_date"],
                "hit_2r_date": result["hit_2r_date"], "hit_stop_date": result["hit_stop_date"]})
    signals.sort(key=lambda item: (item["signal_date"], item["scan_timestamp"], item["symbol"]), reverse=True)
    resolved_statuses = {"TARGET_2R", "TARGET_1R_ONLY", "STOP_AFTER_1R", "STOP_FIRST", "NO_LEVEL_HIT"}

    def metrics(items):
        resolved = [item for item in items if item["status"] in resolved_statuses]
        reached_1r = sum(item["hit_1r"] and item["status"] != "AMBIGUOUS_SAME_CANDLE" for item in items)
        resolved_1r = sum(item["hit_1r"] for item in resolved)
        return {"total": len(items), "resolved": len(resolved),
            "reached_1r": reached_1r,
            "reached_1r_resolved": resolved_1r,
            "reached_1r_pending": sum(item["status"] == "TARGET_1R_PENDING" and item["hit_1r"] for item in items),
            "reached_2r": sum(item["hit_2r"] for item in resolved),
            "stop_before_1r": sum(item["status"] == "STOP_FIRST" for item in resolved),
            "stop_after_1r": sum(item["status"] == "STOP_AFTER_1R" for item in resolved),
            "no_level_hit": sum(item["status"] == "NO_LEVEL_HIT" for item in resolved),
            "pending": sum(item["status"] in ("PENDING", "TARGET_1R_PENDING") for item in items),
            "unclear_or_missing": sum(item["status"] not in resolved_statuses |
                {"PENDING", "TARGET_1R_PENDING"} for item in items),
            "first_1r_rate_pct": round(resolved_1r / len(resolved) * 100, 2) if len(resolved) >= 30 else None,
            "minimum_for_rate": 30}

    return {"as_of": today.isoformat(), "selection_basis": "First dated 95+ verified signal per stock per saved selection week",
        "research": metrics(signals),
        "scanner_eligible": metrics([item for item in signals if item["eligible"]]),
        "approved": metrics([item for item in signals if item["approved_for_week"]]),
        "signals": signals,
        "limitations": "Reference levels checked against up to five later completed daily candles after publication. No broker fill, charges or realized profit is inferred. Current-membership universe and small samples limit validation."}


def update_matured_portfolio_outcomes(db_path: Path = DEFAULT_DB) -> int:
    """Add separate simulated outcomes only after five subsequent completed candles exist."""
    migrate(db_path)
    count = 0
    with connect(db_path) as db:
        positions = rows(db, """SELECT p.*, w.scan_id, s.trading_date, s.scan_timestamp, v.config_json FROM portfolio_positions p
          JOIN weekly_portfolios w ON w.id=p.portfolio_id JOIN scan_runs s ON s.id=w.scan_id
          JOIN strategy_versions v ON v.id=w.strategy_version
          LEFT JOIN portfolio_outcomes o ON o.portfolio_id=p.portfolio_id AND o.symbol=p.symbol
          WHERE o.symbol IS NULL AND p.quantity>0""")
        for position in positions:
            available_date = max(position["trading_date"], position["scan_timestamp"][:10])
            candles = rows(db, """SELECT trading_date,open,high,low,close FROM historical_ohlcv
              WHERE symbol=? AND trading_date>? AND quality_status='adjusted_ohlcv'
              ORDER BY trading_date LIMIT 5""", (position["symbol"], available_date))
            if len(candles) < 5:
                continue
            config = json.loads(position["config_json"])
            slip = float(config.get("slippage_bps", 10)) / 10_000
            charge = float(config.get("charges_bps", 15)) / 10_000
            entry = candles[0]["open"] * (1 + slip)
            stop, target = position["stop"], position["target2"]
            if entry <= stop:
                continue
            exit_raw, exit_day, outcome = candles[-1]["close"], candles[-1]["trading_date"], "time_exit"
            for candle in candles:
                if candle["open"] <= stop:
                    exit_raw, exit_day, outcome = candle["open"], candle["trading_date"], "gap_stop"
                elif candle["open"] >= target:
                    exit_raw, exit_day, outcome = candle["open"], candle["trading_date"], "gap_target"
                elif candle["low"] <= stop:
                    exit_raw, exit_day, outcome = stop, candle["trading_date"], "stop"
                elif candle["high"] >= target:
                    exit_raw, exit_day, outcome = target, candle["trading_date"], "target"
                else:
                    continue
                break
            exit_price = exit_raw * (1 - slip)
            qty = position["quantity"]
            pnl = qty * (exit_price - entry) - qty * (entry + exit_price) * charge
            db.execute("""INSERT OR IGNORE INTO portfolio_outcomes(portfolio_id,symbol,actual_entry,
              actual_exit,exit_date,realized_net_pnl,outcome,updated_at) VALUES(?,?,?,?,?,?,?,?)""",
              (position["portfolio_id"], position["symbol"], round(entry, 2), round(exit_price, 2),
               exit_day, round(pnl, 2), f"simulated_{outcome}", timestamp()))
            count += 1
    return count


def import_signal_outcomes(output_dir: Path, db_path: Path = DEFAULT_DB) -> int:
    """Mirror immutable JSONL signal results into SQLite without changing original signals."""
    path = output_dir / "signal_outcomes.jsonl"
    if not path.exists():
        return 0
    count = 0
    with connect(db_path) as db:
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                outcome = json.loads(line)
                signal = db.execute("""SELECT id FROM signal_history WHERE symbol=? AND trading_date=?
                  ORDER BY strategy_version DESC LIMIT 1""", (outcome["symbol"], outcome["date"])).fetchone()
            except (ValueError, KeyError):
                continue
            if signal:
                cursor = db.execute("""INSERT OR IGNORE INTO signal_outcomes(signal_id,outcome,exit_date,
                  exit_price,mfe_pct,mae_pct,updated_at) VALUES(?,?,?,?,?,?,?)""",
                  (signal[0], outcome.get("outcome", "unknown"), outcome.get("exit_date"),
                   outcome.get("exit"), outcome.get("mfe_pct"), outcome.get("mae_pct"), timestamp()))
                count += cursor.rowcount
    return count


def strategy_analytics(db_path: Path = DEFAULT_DB, minimum_sample: int = 30) -> dict:
    migrate(db_path)
    with connect(db_path) as db:
        run = db.execute("SELECT * FROM backtest_runs WHERE mode='basket' ORDER BY id DESC LIMIT 1").fetchone()
        if not run:
            return {"status": "INSUFFICIENT HISTORICAL DATA", "score_bands": [], "weekly_trend": []}
        summary = json.loads(run["summary_json"])
        trades = rows(db, "SELECT * FROM backtest_trades WHERE run_id=? ORDER BY signal_date, symbol", (run["id"],))
        split = summary.get("validation", {}).get("start")
        validation = [trade for trade in trades if split and trade["signal_date"] >= split]
        bands = []
        for name, low, high in (("95–100", 95, 100), ("90–94", 90, 95),
                                ("80–89", 80, 90), ("70–79", 70, 80)):
            sample = [trade for trade in validation if trade["signal_score"] is not None
                      and low <= trade["signal_score"] < high + (1 if high == 100 else 0)]
            wins = sum(trade["net_pnl"] > 0 for trade in sample)
            bands.append({"band": name, "sample_size": len(sample),
                "status": "sufficient" if len(sample) >= minimum_sample else "INSUFFICIENT HISTORICAL DATA",
                "net_win_rate_pct": round(wins / len(sample) * 100, 2) if len(sample) >= minimum_sample else None,
                "ci95_pct": wilson_interval(wins, len(sample)) if len(sample) >= minimum_sample else None,
                "average_net_return_pct": round(sum(t["net_return_pct"] for t in sample) / len(sample), 2)
                                          if len(sample) >= minimum_sample else None})
        weekly = {}
        for trade in trades:
            weekly[trade["signal_date"]] = weekly.get(trade["signal_date"], 0.0) + float(trade["net_pnl"])
        capital = float(summary["assumptions"]["initial_capital"])
        cumulative = capital
        trend = []
        for day, pnl in sorted(weekly.items()):
            prior = cumulative
            cumulative += pnl
            trend.append({"week": week_start(day), "net_pnl": round(pnl, 2),
                "return_pct": round(pnl / prior * 100, 2),
                "cumulative_return_pct": round((cumulative / capital - 1) * 100, 2),
                "nifty_weekly_pct": None})
        losses_in_row = worst_streak = 0
        for item in trend:
            losses_in_row = losses_in_row + 1 if item["net_pnl"] < 0 else 0
            worst_streak = max(worst_streak, losses_in_row)
        return {"status": "historical_backtest_only", "method": "Chronological validation-half executed trades; current Nifty 500 constituents cause survivorship bias",
            "score_bands": bands, "weekly_trend": trend,
            "weekly_metrics": {"portfolios": len(trend),
                "positive_weeks": sum(item["net_pnl"] > 0 for item in trend),
                "negative_weeks": sum(item["net_pnl"] < 0 for item in trend),
                "longest_losing_streak": worst_streak,
                "best_week_pct": max((item["return_pct"] for item in trend), default=None),
                "worst_week_pct": min((item["return_pct"] for item in trend), default=None)},
            "indicator_effectiveness": "INSUFFICIENT HISTORICAL DATA",
            "sector_effectiveness": "INSUFFICIENT HISTORICAL DATA",
            "benchmark_weekly_status": "Unavailable in the imported backtest; total Nifty return is available"}


def stock_history_summary(symbol: str, as_of: str, db_path: Path = DEFAULT_DB) -> dict:
    migrate(db_path)
    with connect(db_path) as db:
        records = rows(db, """SELECT trading_date,open,high,low,close,volume FROM historical_ohlcv
          WHERE symbol=? AND trading_date<=? ORDER BY trading_date""", (symbol, as_of))
    if not records:
        return {"status": "INSUFFICIENT HISTORICAL DATA", "sample_size": 0}
    frame = pd.DataFrame(records).set_index("trading_date")
    frame.columns = [column.capitalize() for column in frame.columns]
    return trailing_outcomes(frame, as_of)
