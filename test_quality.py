"""Regression checks for incomplete feeds, indicators, persistence and API data."""

import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

import app
from database import connect, migrate, store_ohlcv
from market_analysis import build_market_analysis
from screener import analyse, save_results, update_signal_outcomes, scan_file_lock, align_histories_to_benchmark, completed_benchmark_history


def history(length=230):
    dates = pd.bdate_range("2025-01-01", periods=length)
    close = pd.Series(np.linspace(100, 160, length), index=dates)
    frame = pd.DataFrame({"Open": close - .5, "High": close + 1,
                          "Low": close - 1, "Close": close, "Volume": 1000}, index=dates)
    return frame


class QualityTests(unittest.TestCase):
    def test_tuesday_does_not_label_friday_data_as_latest_session(self):
        now = datetime.fromisoformat("2026-11-24T09:00:00+05:30")
        self.assertEqual(app.data_freshness("2026-11-20", True, now), "awaiting_scan")
        monday = datetime.fromisoformat("2026-11-23T09:00:00+05:30")
        self.assertEqual(app.data_freshness("2026-11-20", True, monday), "last_completed_session")

    def test_chart_reuses_verified_database_candles(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder)
            frame = history(230)
            day = str(frame.index[-1].date())
            (output / "scan_status.json").write_text(json.dumps({"status": "complete",
                "data_date": day}), encoding="utf-8")
            db_path = output / "scanner.sqlite3"
            migrate(db_path)
            with connect(db_path) as db:
                store_ohlcv(db, {"AAA": frame})
            with patch.object(app, "OUTPUT", output), patch.object(app, "SCAN_STATUS", output / "scan_status.json"), \
                 patch("app.yf.download", side_effect=AssertionError("Unnecessary provider fetch")):
                result = app.chart("AAA")
            self.assertEqual(len(result["candles"]), 230)

    def test_later_stock_candle_is_not_mixed_with_stale_benchmark(self):
        frame = history(230)
        benchmark_date = frame.index[-2]
        aligned = align_histories_to_benchmark({"AAA": frame}, benchmark_date)
        self.assertEqual(aligned["AAA"].index[-1], benchmark_date)
        self.assertEqual(len(aligned["AAA"]), 229)

    def test_missed_session_can_be_scanned_next_morning_without_using_today_candle(self):
        frame = history(230)
        next_morning = datetime.fromisoformat(f"{frame.index[-1].date()}T09:00:00+05:30")
        completed = completed_benchmark_history(frame, next_morning)
        self.assertEqual(completed.index[-1], frame.index[-2])
        after_close = next_morning.replace(hour=17)
        self.assertEqual(completed_benchmark_history(frame, after_close).index[-1], frame.index[-1])

    def test_manual_and_scheduled_scan_cannot_overlap(self):
        with tempfile.TemporaryDirectory() as folder:
            with scan_file_lock(Path(folder)):
                with self.assertRaisesRegex(RuntimeError, "already running"):
                    with scan_file_lock(Path(folder)):
                        pass

    def test_indicators_and_score_are_bounded(self):
        stock = history()
        nifty = history()
        stock.loc[stock.index[-1], "Close"] = 165
        stock.loc[stock.index[-1], "High"] = 166
        stock.loc[stock.index[-1], "Volume"] = 2000
        row = analyse("TEST", stock, nifty)
        self.assertAlmostEqual(row["ema20"], float(stock.Close.ewm(span=20, adjust=False).mean().iloc[-1]), places=2)
        self.assertEqual(row["volume_x"], 2)
        self.assertEqual(row["breakout_10d"], round(float(stock.High.iloc[-11:-1].max()), 2))
        self.assertTrue(0 <= row["score"] <= 100)
        self.assertAlmostEqual(row["score"], sum(row[key] for key in
            ("trend_points", "rsi_points", "volume_points", "breakout_points", "relative_points", "macd_points")), places=1)
        self.assertIsNotNone(row["ema200"])

    def test_incomplete_scan_does_not_overwrite_saved_results(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder)
            target = output / "all_scores.csv"
            target.write_text("existing", encoding="utf-8")
            ranked = pd.DataFrame([{"symbol": "ABC", "eligible": True, "date": "2026-11-20"}])
            ranked.attrs["scan_quality"] = {"successful": 2, "attempted": 500,
                                            "coverage_pct": .4, "sufficient": False}
            with self.assertRaisesRegex(RuntimeError, "Incomplete provider data"):
                save_results(ranked, output)
            self.assertEqual(target.read_text(encoding="utf-8"), "existing")

    def test_breadth_reports_partial_coverage(self):
        nifty = history(30)
        with patch("market_analysis.yf.download", side_effect=RuntimeError("offline")):
            result = build_market_analysis(nifty, [{"symbol": "A", "industry": "X",
                "day_return_pct": 1, "five_day_return_pct": 2}], 500)
        self.assertEqual(result["breadth"]["status"], "insufficient_data")
        self.assertEqual(result["breadth"]["missing"], 499)

    def test_market_indexes_align_to_benchmark_date(self):
        nifty = history(229)
        later_index = history(230)
        with patch("market_analysis.yf.download", return_value=later_index):
            result = build_market_analysis(nifty, [{"symbol": "A", "industry": "X",
                "day_return_pct": 1, "five_day_return_pct": 2}], 1)
        self.assertIsNotNone(result["indices"]["Bank Nifty"])
        self.assertIsNotNone(result["indices"]["Nifty Midcap 50"])

    def test_dashboard_verification_matches_saved_coverage(self):
        result = app.dashboard_data()
        expected = bool(result["quality"].get("sufficient") and
                        result["quality"].get("data_date") == result["meta"]["data_date"] and
                        result["quality"].get("status") == "complete")
        self.assertEqual(result["meta"]["verified"], expected)
        self.assertEqual(result["counts"]["weekly_shortlist"], len(result["top10"]))

    def test_signals_append_without_duplicate(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "signals.jsonl"
            ranked = pd.DataFrame([{"date": "2026-11-20", "symbol": "ABC", "score": 85,
                "close": 100, "stop": 95, "target_1r": 105, "target_2r": 110,
                "rsi14": 60, "ema20": 98, "ema50": 97, "volume_x": 2,
                "relative_10d_pct": 2, "macd": 1, "eligible": True}])
            save_results(ranked, Path(folder))
            save_results(ranked, Path(folder))
            self.assertEqual(len(path.read_text(encoding="utf-8").splitlines()), 1)

    def test_signal_outcome_uses_next_open_and_stop_priority(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder)
            (output / "signals.jsonl").write_text(json.dumps({"date": "2026-11-20",
                "symbol": "ABC", "stop": 95}) + "\n", encoding="utf-8")
            index = pd.bdate_range("2026-11-23", periods=5)
            candles = pd.DataFrame({"Open": [100] * 5, "High": [112] * 5,
                                    "Low": [94] * 5, "Close": [100] * 5}, index=index)
            update_signal_outcomes(output, {"ABC": candles})
            update_signal_outcomes(output, {"ABC": candles})
            outcomes = (output / "signal_outcomes.jsonl").read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(outcomes), 1)
            self.assertEqual(json.loads(outcomes[0])["outcome"], "stop-loss hit")


if __name__ == "__main__":
    unittest.main()
