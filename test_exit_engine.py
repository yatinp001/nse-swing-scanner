import json
import tempfile
import unittest
from pathlib import Path

from database import connect, migrate, upsert_stock
from exit_engine import review_position
from repository import add_trade, refresh_exit_reviews, trades_history


TRADE = {"entry_date": "2026-11-20", "stop_price": 95, "target_price": 110}
CANDLE = {"close": 102, "low": 99, "high": 105, "score": 88,
          "ema20": 98, "ema50": 94, "macd": 2, "macd_signal": 1}


class ExitRuleTests(unittest.TestCase):
    def test_hold_and_price_exits(self):
        self.assertEqual(review_position(TRADE, CANDLE, "2026-11-23", 1)["action"], "HOLD")
        self.assertEqual(review_position(TRADE, {**CANDLE, "low": 94}, "2026-11-23", 1)["action"], "EXIT_ALERT")
        self.assertEqual(review_position(TRADE, {**CANDLE, "high": 111}, "2026-11-23", 1)["action"], "EXIT_ALERT")
        self.assertEqual(review_position(TRADE, {**CANDLE, "low": 94, "high": 111}, "2026-11-23", 1)["action"], "CHECK_EXECUTION")

    def test_reversal_holding_limit_and_missing_data(self):
        trade = {**TRADE, "stop_price": 80}
        bearish = {**CANDLE, "close": 85, "low": 84, "ema20": 90, "ema50": 95,
                   "macd": -1, "macd_signal": 0}
        self.assertEqual(review_position(trade, bearish, "2026-11-23", 1)["action"], "EXIT_ALERT")
        self.assertEqual(review_position(TRADE, CANDLE, "2026-11-27", 5)["action"], "EXIT_ALERT")
        self.assertEqual(review_position(TRADE, CANDLE, "2026-11-20", 0)["action"], "DATA_PENDING")
        self.assertEqual(review_position(TRADE, None, "2026-11-23", 1)["action"], "DATA_PENDING")
        self.assertEqual(review_position({**TRADE, "stop_price": None}, CANDLE, "2026-11-23", 1)["action"], "PLAN_MISSING")

    def test_saved_review_is_unique_and_trade_plan_is_preserved(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "scanner.sqlite3"
            migrate(path)
            with connect(path) as db:
                upsert_stock(db, "RELIANCE")
                scan = db.execute("""INSERT INTO scan_runs
                    (scan_timestamp,trading_date,source,strategy_version,status)
                    VALUES(?,?,?,?,?)""", ("2026-11-23T17:00:00+05:30", "2026-11-23", "test", 7, "verified"))
                db.execute("""INSERT INTO daily_scan_results
                    (scan_id,symbol,trading_date,eligible,quality_status,payload_json)
                    VALUES(?,?,?,?,?,?)""", (scan.lastrowid, "RELIANCE", "2026-11-23", 1, "verified", json.dumps(CANDLE)))
            trade = add_trade({"symbol": "RELIANCE", "trade_type": "manual", "entry_date": "2026-11-20",
                               "entry_price": 100, "quantity": 2, "stop_price": 95, "target_price": 110}, path)
            self.assertEqual(trade["stop_price"], 95)
            self.assertEqual(trades_history(path)[0]["latest_action"], "HOLD")
            self.assertEqual(refresh_exit_reviews(path), 0)
            with connect(path) as db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM trade_exit_reviews").fetchone()[0], 1)

    def test_exit_alert_stays_visible_until_actual_exit_is_recorded(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "scanner.sqlite3"
            migrate(path)
            with connect(path) as db:
                upsert_stock(db, "RELIANCE")
                first = db.execute("""INSERT INTO scan_runs
                    (scan_timestamp,trading_date,source,strategy_version,status)
                    VALUES(?,?,?,?,?)""", ("2026-11-23T17:00:00+05:30", "2026-11-23", "test", 7, "verified"))
                db.execute("""INSERT INTO daily_scan_results
                    (scan_id,symbol,trading_date,eligible,quality_status,payload_json)
                    VALUES(?,?,?,?,?,?)""", (first.lastrowid, "RELIANCE", "2026-11-23", 1,
                    "verified", json.dumps({**CANDLE, "low": 94})))
            add_trade({"symbol": "RELIANCE", "trade_type": "manual", "entry_date": "2026-11-20",
                       "entry_price": 100, "quantity": 2, "stop_price": 95, "target_price": 110}, path)
            self.assertEqual(trades_history(path)[0]["latest_action"], "EXIT_ALERT")
            with connect(path) as db:
                second = db.execute("""INSERT INTO scan_runs
                    (scan_timestamp,trading_date,source,strategy_version,status)
                    VALUES(?,?,?,?,?)""", ("2026-11-24T17:00:00+05:30", "2026-11-24", "test", 7, "verified"))
                db.execute("""INSERT INTO daily_scan_results
                    (scan_id,symbol,trading_date,eligible,quality_status,payload_json)
                    VALUES(?,?,?,?,?,?)""", (second.lastrowid, "RELIANCE", "2026-11-24", 1,
                    "verified", json.dumps(CANDLE)))
            self.assertEqual(refresh_exit_reviews(path), 1)
            latest = trades_history(path)[0]
            self.assertEqual(latest["latest_action"], "EXIT_ALERT")
            self.assertIn("Open alert from 2026-11-23", latest["latest_reason"])


if __name__ == "__main__":
    unittest.main()
