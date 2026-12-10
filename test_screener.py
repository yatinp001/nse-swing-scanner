import tempfile
import unittest
from pathlib import Path

import pandas as pd

from screener import clean_history, position_plan, save_results


class WeeklyShortlistTests(unittest.TestCase):
    def test_zero_index_volume_does_not_discard_completed_ohlc(self):
        candle = pd.DataFrame([{"Open": 100, "High": 102, "Low": 99,
                                "Close": 101, "Volume": 0}],
                              index=pd.to_datetime(["2026-11-30"]))
        self.assertTrue(clean_history(candle).empty)
        self.assertEqual(len(clean_history(candle, require_volume=False)), 1)

    def test_cash_quantity_obeys_risk_and_capital(self):
        plan = position_plan(100_000, 727.90, 691.55)
        self.assertLessEqual(plan["planned_risk"], 1_000)
        self.assertLessEqual(plan["investment"], 100_000)
        self.assertEqual(plan["quantity"], 27)

    def test_pick_stays_locked_during_week_and_rotates_next_week(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder)
            first = pd.DataFrame([{"symbol": "AAA", "date": "2026-11-23", "score": 85, "eligible": True}])
            second = pd.DataFrame([{"symbol": "BBB", "date": "2026-11-24", "score": 95, "eligible": True}])
            next_week = pd.DataFrame([{"symbol": "CCC", "date": "2026-11-30", "score": 90, "eligible": True}])
            save_results(first, output)
            save_results(second, output)
            self.assertEqual(pd.read_csv(output / "weekly_top10.csv").iloc[0]["symbol"], "AAA")
            save_results(next_week, output)
            self.assertEqual(pd.read_csv(output / "weekly_top10.csv").iloc[0]["symbol"], "CCC")

    def test_no_eligible_stock_does_not_force_pick(self):
        with tempfile.TemporaryDirectory() as folder:
            scores = pd.DataFrame([{"symbol": "AAA", "date": "2026-11-23", "score": 90, "eligible": False}])
            save_results(scores, Path(folder))
            self.assertTrue(pd.read_csv(Path(folder) / "weekly_top10.csv").empty)

    def test_friday_pick_is_kept_on_monday(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder)
            friday = pd.DataFrame([{"symbol": "AAA", "date": "2026-11-20", "score": 90, "eligible": True}])
            monday = pd.DataFrame([{"symbol": "BBB", "date": "2026-11-23", "score": 95, "eligible": True}])
            save_results(friday, output)
            save_results(monday, output)
            pick = pd.read_csv(output / "weekly_top10.csv").iloc[0]
            self.assertEqual(pick["symbol"], "AAA")
            self.assertEqual(pick["selection_week"], "2026-11-23")

    def test_shortlist_is_capped_at_ten(self):
        with tempfile.TemporaryDirectory() as folder:
            rows = [{"symbol": f"S{i:02d}", "date": "2026-11-20", "score": 100-i,
                     "eligible": True} for i in range(12)]
            save_results(pd.DataFrame(rows), Path(folder))
            shortlist = pd.read_csv(Path(folder) / "weekly_top10.csv")
            self.assertEqual(len(shortlist), 10)
            self.assertEqual(shortlist.iloc[0]["symbol"], "S00")
            self.assertEqual(shortlist.iloc[-1]["symbol"], "S09")


if __name__ == "__main__":
    unittest.main()
