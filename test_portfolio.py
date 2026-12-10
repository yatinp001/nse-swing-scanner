import sqlite3
import tempfile
import unittest
from datetime import date
from pathlib import Path

import pandas as pd

from database import connect, migrate, store_ohlcv, backup_database, restore_database, upsert_stock
from portfolio_engine import PortfolioConfig, market_regime, select_portfolio, trailing_outcomes, _position
from repository import (initialize, persist_scan, weekly_comparison, weekly_review_archive, signal_accuracy_report, get_settings,
                        save_settings, add_trade, close_trade, trades_history,
                        update_matured_portfolio_outcomes)
from test_quality import history


def bullish_market(date):
    return {"date": date, "indices": {name: {"trend": "Bullish"} for name in
            ("Nifty 50", "Bank Nifty", "Nifty Midcap 50")},
            "breadth": {"coverage_pct": 100, "advance_pct": 65, "advances": 2,
                        "declines": 0, "unchanged": 0}, "sectors": []}


class PortfolioTests(unittest.TestCase):
    def test_weekly_comparison_without_saved_portfolios(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "scanner.sqlite3"
            result = weekly_comparison(path)
            self.assertIsNone(result["current"])
            self.assertIsNone(result["previous"])
            self.assertEqual(result["score_changes"], {})
            self.assertEqual(result["status"], "INSUFFICIENT HISTORICAL DATA")

    def test_weekly_review_counts_only_approved_positions(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "scanner.sqlite3"
            migrate(path)
            with connect(path) as db:
                db.execute("INSERT INTO strategy_versions(id,name,config_json,effective_at,active) VALUES(7,'test','{}','2026-11-20',1)")
                for symbol in ("PASS", "FAIL", "RESEARCH"):
                    upsert_stock(db, symbol)
                db.execute("""INSERT INTO scan_runs(scan_timestamp,trading_date,source,strategy_version,status)
                  VALUES('2026-11-20','2026-11-20','test',7,'verified')""")
                scan_id = db.execute("SELECT id FROM scan_runs").fetchone()[0]
                for symbol in ("PASS", "FAIL", "RESEARCH"):
                    db.execute("""INSERT INTO daily_scan_results(scan_id,symbol,trading_date,score,stop,target1,target2,eligible,quality_status,payload_json)
                      VALUES(?,?,'2026-11-20',98,95,105,110,1,'verified','{"close":100}')""", (scan_id, symbol))
                db.execute("""INSERT INTO scan_runs(scan_timestamp,trading_date,source,strategy_version,status)
                  VALUES('2026-11-23T17:00:00+05:30','2026-11-23','test',7,'verified')""")
                later_scan = db.execute("SELECT id FROM scan_runs WHERE trading_date='2026-11-23'").fetchone()[0]
                db.execute("""INSERT INTO daily_scan_results(scan_id,symbol,trading_date,score,stop,target1,target2,eligible,quality_status,payload_json)
                  VALUES(?,'RESEARCH','2026-11-23',97,95,105,110,1,'verified','{"close":100}')""", (later_scan,))
                db.execute("""INSERT INTO weekly_portfolios(week_start,week_end,created_at,strategy_version,
                  scan_id,capital,allocated_capital,planned_risk,selected_count,classification,status,diagnostics_json)
                  VALUES('2026-11-23','2026-11-27','2026-11-20',7,?,30000,200,10,2,'MODERATE PORTFOLIO SETUP','research','{}')""", (scan_id,))
                portfolio_id = db.execute("SELECT id FROM weekly_portfolios").fetchone()[0]
                for rank, symbol in enumerate(("PASS", "FAIL"), 1):
                    db.execute("""INSERT INTO portfolio_positions(portfolio_id,symbol,rank,score,entry_reference,stop,target1,target2,
                      quantity,investment,weight_pct,planned_risk,status,diagnostics_json)
                      VALUES(?,?,?,98,100,95,105,110,1,100,50,5,'planned','{}')""", (portfolio_id, symbol, rank))
                for symbol, high, low in (("PASS", 106, 99), ("FAIL", 101, 94), ("RESEARCH", 106, 99)):
                    db.execute("""INSERT INTO historical_ohlcv(symbol,trading_date,open,high,low,close,volume,source,quality_status)
                      VALUES(?,'2026-11-23',100,?,?,100,1000,'test','adjusted_ohlcv')""", (symbol, high, low))
            review = weekly_review_archive(path, today=date(2026, 11, 30))
            self.assertEqual(review["approved_outcomes"], {"total": 2, "reached_1r": 1,
                "stop_before_1r": 1, "pending_or_other": 0})
            self.assertEqual(review["portfolio"]["score_95_outcomes"]["total"], 3)
            self.assertEqual(review["scan_dates"], ["2026-11-20", "2026-11-23"])
            self.assertEqual(review["daily_95_signals"][0]["first_95_date_this_week"], "2026-11-20")
            self.assertEqual(review["daily_95_signals"][0]["entry_review_date"], "2026-11-23")
            self.assertEqual(review["daily_95_signals"][0]["entry_date_basis"], "observed_session")
            self.assertEqual(review["daily_95_outcomes"]["total"], 4)
            self.assertEqual(review["daily_95_outcomes"]["hit_1r"], 2)
            self.assertEqual(review["daily_95_outcomes"]["hit_stop"], 1)
            self.assertEqual(review["daily_95_outcomes"]["pending"], 3)
            repeated = [signal for signal in review["daily_95_signals"] if signal["symbol"] == "RESEARCH"]
            self.assertEqual([signal["trading_date"] for signal in repeated], ["2026-11-20", "2026-11-23"])
            self.assertEqual([signal["level_review"]["status"] for signal in repeated],
                             ["TARGET_1R_PENDING", "PENDING"])
            aged = weekly_review_archive(path, today=date(2026, 12, 15))
            self.assertEqual(aged["daily_95_outcomes"]["pending"], 0)
            self.assertEqual(aged["daily_95_outcomes"]["stale_data"], 3)
            self.assertEqual(aged["daily_95_outcomes"]["hit_stop"], 1)
            with connect(path) as db:
                for day in ("2026-11-23", "2026-11-24", "2026-11-25", "2026-11-26", "2026-11-27",
                            "2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04"):
                    db.execute("""INSERT INTO scan_runs(scan_timestamp,trading_date,source,strategy_version,status)
                      VALUES(?,?,?,7,'verified')""", (day, day, "market"))
                    market_scan_id = db.execute("SELECT id FROM scan_runs WHERE trading_date=? AND source='market'", (day,)).fetchone()[0]
                    db.execute("""INSERT INTO market_snapshot_versions(scan_id,trading_date,snapshot_json,regime,created_at)
                      VALUES(?,?,'{}','Neutral',?)""", (market_scan_id, day, day))
            missing = weekly_review_archive(path, today=date(2026, 12, 5))
            self.assertEqual(missing["daily_95_outcomes"]["pending"], 0)
            self.assertEqual(missing["daily_95_outcomes"]["data_gap"], 3)
            accuracy = signal_accuracy_report(path, today=date(2026, 12, 5))
            self.assertEqual(accuracy["research"]["total"], 3)
            self.assertEqual(accuracy["research"]["reached_1r"], 2)
            self.assertEqual(accuracy["research"]["stop_before_1r"], 1)
            self.assertEqual(accuracy["approved"]["total"], 2)
            self.assertIsNone(accuracy["research"]["first_1r_rate_pct"])

    def test_delayed_scan_does_not_count_prepublication_target_or_buy_date(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "scanner.sqlite3"
            migrate(path)
            with connect(path) as db:
                db.execute("INSERT INTO strategy_versions(id,name,config_json,effective_at,active) VALUES(7,'test','{}','2026-11-20',1)")
                upsert_stock(db, "LATE")
                db.execute("""INSERT INTO scan_runs(scan_timestamp,trading_date,source,strategy_version,status)
                  VALUES('2026-11-23T16:20:00+05:30','2026-11-20','test',7,'verified')""")
                scan_id = db.execute("SELECT id FROM scan_runs").fetchone()[0]
                db.execute("""INSERT INTO daily_scan_results(scan_id,symbol,trading_date,score,stop,target1,target2,eligible,quality_status,payload_json)
                  VALUES(?,'LATE','2026-11-20',98,95,105,110,1,'verified','{"close":100}')""", (scan_id,))
                db.execute("""INSERT INTO weekly_portfolios(week_start,week_end,created_at,strategy_version,
                  scan_id,capital,allocated_capital,planned_risk,selected_count,classification,status,diagnostics_json)
                  VALUES('2026-11-23','2026-11-27','2026-11-23',7,?,30000,0,0,0,'NO TRADE','no_trade','{}')""", (scan_id,))
                for day, high, low in (("2026-11-23", 106, 99), ("2026-11-25", 101, 94)):
                    db.execute("""INSERT INTO historical_ohlcv(symbol,trading_date,open,high,low,close,volume,source,quality_status)
                      VALUES('LATE',?,100,?,?,100,1000,'test','adjusted_ohlcv')""", (day, high, low))
            review = weekly_review_archive(path, today=date(2026, 11, 30))
            signal = review["daily_95_signals"][0]
            self.assertEqual(signal["trading_date"], "2026-11-20")
            self.assertEqual(signal["scan_timestamp"], "2026-11-23T16:20:00+05:30")
            self.assertEqual(signal["entry_review_date"], "2026-11-25")
            self.assertEqual(signal["level_review"]["status"], "STOP_FIRST")
            self.assertEqual(review["portfolio"]["shortlist"][0]["level_review"]["status"], "STOP_FIRST")

    def test_no_trade_weeks_still_compare_saved_scan_shortlists(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "scanner.sqlite3"
            migrate(path)
            with connect(path) as db:
                db.execute("INSERT INTO strategy_versions(id,name,config_json,effective_at,active) VALUES(7,'test','{}','2026-11-20',1)")
                for symbol in ("AAA", "BBB"):
                    upsert_stock(db, symbol)
                for week, day, symbol, score in (("2026-11-23", "2026-11-20", "AAA", 98),
                                                 ("2026-11-30", "2026-11-27", "BBB", 96)):
                    db.execute("""INSERT INTO scan_runs(scan_timestamp,trading_date,source,strategy_version,status)
                      VALUES(?,?,?,7,'complete')""", (day, day, "test"))
                    scan_id = db.execute("SELECT id FROM scan_runs WHERE trading_date=? AND source='test'", (day,)).fetchone()[0]
                    db.execute("""INSERT INTO daily_scan_results(scan_id,symbol,trading_date,score,stop,target1,target2,eligible,quality_status,payload_json)
                      VALUES(?,?,?,?,95,105,110,1,'verified',?)""", (scan_id, symbol, day, score,
                        f'{{"symbol":"{symbol}","close":100}}'))
                    db.execute("""INSERT INTO weekly_portfolios(week_start,week_end,created_at,strategy_version,
                      scan_id,capital,allocated_capital,planned_risk,selected_count,classification,status,diagnostics_json)
                      VALUES(?,?,?,7,?,30000,0,0,0,'NO TRADE','no_trade','{}')""",
                      (week, day, day, scan_id))
                db.execute("""INSERT INTO historical_ohlcv(symbol,trading_date,open,high,low,close,volume,source,quality_status)
                  VALUES('AAA','2026-11-23',101,102,94,101,1000,'test','adjusted_ohlcv')""")
            comparison = weekly_comparison(path)
            self.assertEqual(comparison["status"], "available")
            self.assertEqual(comparison["new"], ["BBB"])
            self.assertEqual(comparison["removed"], ["AAA"])
            self.assertEqual(comparison["previous"]["shortlist"][0]["observed_sessions"], 1)
            self.assertEqual(comparison["previous"]["shortlist"][0]["observed_return_pct"], 1.0)
            self.assertEqual(comparison["previous"]["shortlist"][0]["highest_observed_high"], 102)
            self.assertEqual(comparison["previous"]["shortlist"][0]["movement_status"], "pending")
            self.assertEqual(comparison["previous"]["shortlist"][0]["level_review"]["status"], "STOP_FIRST")
            self.assertEqual(comparison["previous"]["score_95_outcomes"]["hit_stop"], 1)
            self.assertEqual(comparison["previous"]["selected_count"], 0)
            archive = weekly_review_archive(path, today=date(2026, 11, 30))
            self.assertEqual(archive["weeks"], ["2026-11-30", "2026-11-23"])
            self.assertEqual(archive["selected_week"], "2026-11-23")
            self.assertEqual(archive["approved_outcomes"]["total"], 0)
            self.assertEqual(archive["portfolio"]["score_95_outcomes"]["hit_stop"], 1)
            current = weekly_review_archive(path, "2026-11-30", date(2026, 11, 30))
            self.assertTrue(current["is_current_week"])
            self.assertEqual(current["previous_summary"]["week_start"], "2026-11-23")
            with self.assertRaises(ValueError):
                weekly_review_archive(path, "2026-10-05", date(2026, 11, 30))

    def test_exact_net_two_r_target_survives_float_rounding(self):
        row = {"symbol": "AAA", "score": 98, "close": 727.9, "stop": 691.55,
               "target_1r": 764.25, "target_2r": 800.6, "industry": "A"}
        stats = {"average_5d_pct": 2, "average_downside_5d_pct": -1}
        position = _position(row, stats, PortfolioConfig(max_positions=3,
                                                          max_portfolio_risk_pct=.5))
        self.assertIsNotNone(position)
        self.assertGreaterEqual(position["net_rr"], 2)

    def test_history_estimate_does_not_see_future_candles(self):
        frame = history(230)
        day = str(frame.index[-6].date())
        baseline = trailing_outcomes(frame, day)
        frame.loc[frame.index[-1], "Close"] = 10000
        revised = trailing_outcomes(frame, day)
        self.assertEqual(baseline, revised)
        self.assertEqual(baseline["status"], "sufficient")

    def test_market_regime_requires_complete_market_data(self):
        market = bullish_market("2026-11-20")
        self.assertEqual(market_regime(market)["name"], "Strong Bullish")
        market["breadth"]["coverage_pct"] = 2
        self.assertEqual(market_regime(market)["name"], "Unavailable")

    def test_portfolio_risk_cap_and_correlation_filter(self):
        frame = history(230)
        date = str(frame.index[-1].date())
        ranked = pd.DataFrame([{"symbol": symbol, "date": date, "eligible": True,
            "score": 98, "close": float(frame.Close.iloc[-1]), "stop": float(frame.Close.iloc[-1]) - 5,
            "target_1r": float(frame.Close.iloc[-1]) + 5,
            "target_2r": float(frame.Close.iloc[-1]) + 10, "industry": "A"}
            for symbol in ("AAA", "BBB")])
        portfolio = select_portfolio(ranked, {"AAA": frame, "BBB": frame.copy()}, bullish_market(date),
                                     PortfolioConfig(minimum_samples=30, max_stock_allocation_pct=50))
        self.assertLessEqual(portfolio["planned_risk"], 300)
        self.assertEqual(len(portfolio["positions"]), 1)
        self.assertEqual(portfolio["classification"], "WEAK PORTFOLIO SETUP")

    def test_sqlite_migrations_and_unique_ohlcv(self):
        with tempfile.TemporaryDirectory() as folder:
            db_path = Path(folder) / "scanner.sqlite3"
            migrate(db_path)
            with connect(db_path) as db:
                small = history(2)
                store_ohlcv(db, {"AAA": small})
                store_ohlcv(db, {"AAA": small})
                count = db.execute("SELECT COUNT(*) FROM historical_ohlcv").fetchone()[0]
                version = db.execute("PRAGMA user_version").fetchone()[0]
            self.assertEqual(count, 2)
            self.assertEqual(version, 4)

    def test_database_backup_and_recovery_preserves_rows(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "scanner.sqlite3"
            migrate(path)
            with connect(path) as db:
                store_ohlcv(db, {"AAA": history(2)})
            saved = backup_database(path)
            with connect(path) as db:
                store_ohlcv(db, {"BBB": history(2)})
            previous = restore_database(saved, path)
            self.assertTrue(previous.exists())
            with connect(path) as db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM historical_ohlcv").fetchone()[0], 2)

    def test_legacy_import_preserves_weekly_snapshot(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder)
            pd.DataFrame([{"symbol": "AAA", "date": "2026-11-20", "score": 98,
                "eligible": True, "close": 100, "stop": 95, "selection_week": "2026-11-23"}]).to_csv(output / "weekly_top10.csv", index=False)
            db_path = output / "scanner.sqlite3"
            initialize(output, db_path)
            initialize(output, db_path)
            comparison = weekly_comparison(db_path)
            self.assertEqual(comparison["current"]["selected_count"], 1)
            self.assertEqual(comparison["current"]["classification"], "UNVERIFIED LEGACY")
            self.assertEqual(comparison["status"], "INSUFFICIENT HISTORICAL DATA")

    def test_settings_create_new_version_and_trade_history_is_separate(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "scanner.sqlite3"
            migrate(path)
            original = get_settings(path)
            updated = save_settings(PortfolioConfig(capital=40_000), path)
            self.assertGreater(updated["strategy_version"], original["strategy_version"])
            self.assertEqual(get_settings(path)["config"]["capital"], 40_000)
            trade = add_trade({"symbol": "AAA", "trade_type": "paper", "entry_date": "2026-11-23",
                               "entry_price": 100, "quantity": 2}, path)
            closed = close_trade(trade["id"], "2026-11-25", 110, 2, 1, path)
            self.assertEqual(closed["net_pnl"], 17)
            self.assertEqual(len(trades_history(path)), 1)

    def test_verified_scan_is_transactional_and_weekly_snapshot_is_immutable(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder)
            db_path = output / "scanner.sqlite3"
            frame = history(230)
            day = str(frame.index[-1].date())
            close = float(frame.Close.iloc[-1])
            ranked = pd.DataFrame([{"symbol": "AAA", "date": day, "eligible": True,
                "score": 98, "close": close, "stop": close - 5,
                "target_1r": close + 5, "target_2r": close + 10,
                "industry": "Research", "rsi14": 62}])
            ranked.attrs["scan_quality"] = {"data_date": day, "source": "test adjusted candles",
                "attempted": 1, "successful": 1, "coverage_pct": 100}
            ranked.attrs["market_analysis"] = bullish_market(day)
            ranked.attrs["histories"] = {"AAA": frame}
            first = persist_scan(ranked, output, db_path=db_path)
            ranked.loc[0, "score"] = 70
            persist_scan(ranked, output, db_path=db_path)
            with connect(db_path) as db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM scan_runs").fetchone()[0], 1)
                self.assertEqual(db.execute("SELECT COUNT(*) FROM weekly_portfolios").fetchone()[0], 1)
                self.assertEqual(db.execute("SELECT COUNT(*) FROM signal_history").fetchone()[0], 1)
                self.assertEqual(db.execute("SELECT score FROM daily_scan_results").fetchone()[0], 98)
            self.assertLessEqual(first["planned_risk"], 300)

    def test_weekly_outcome_waits_for_five_completed_candles(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder)
            path = output / "scanner.sqlite3"
            frame = history(230)
            day = str(frame.index[-1].date())
            close = float(frame.Close.iloc[-1])
            ranked = pd.DataFrame([{"symbol": "AAA", "date": day, "eligible": True,
                "score": 98, "close": close, "stop": close - 5,
                "target_1r": close + 5, "target_2r": close + 10, "industry": "A"}])
            ranked.attrs["scan_quality"] = {"data_date": day, "source": "test",
                "attempted": 1, "successful": 1, "coverage_pct": 100}
            ranked.attrs["market_analysis"] = bullish_market(day)
            ranked.attrs["histories"] = {"AAA": frame}
            portfolio = persist_scan(ranked, output, db_path=path)
            if not portfolio["positions"]:
                self.skipTest("Synthetic history has no executable candidate")
            self.assertEqual(update_matured_portfolio_outcomes(path), 0)
            future = history(235).iloc[-5:]
            with connect(path) as db:
                db.execute("UPDATE scan_runs SET scan_timestamp=?", (f"{day}T17:00:00+05:30",))
                store_ohlcv(db, {"AAA": future})
            self.assertEqual(update_matured_portfolio_outcomes(path), 1)
            self.assertEqual(update_matured_portfolio_outcomes(path), 0)
            self.assertEqual(weekly_comparison(path)["current"]["outcome_status"], "complete")


if __name__ == "__main__":
    unittest.main()
