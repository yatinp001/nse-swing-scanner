import unittest
from unittest.mock import patch

import pandas as pd

from backtest import performance, simulate_trade, run_backtest
from test_quality import history


class BacktestExecutionTests(unittest.TestCase):
    def test_next_open_and_same_bar_ambiguity_uses_stop(self):
        dates = pd.bdate_range("2026-01-05", periods=5)
        future = pd.DataFrame({"Open": [100] * 5, "High": [110] * 5,
                               "Low": [95] * 5, "Close": [104] * 5}, index=dates)
        signal = {"symbol": "TEST", "date": "2026-01-02", "stop": 96, "score": 90}
        trade = simulate_trade(signal, future, 25_000, charges_bps=15, slippage_bps=10)
        self.assertEqual(trade["entry_date"], "2026-01-05")
        self.assertEqual(trade["exit_reason"], "stop")
        self.assertEqual(trade["holding_sessions"], 1)
        self.assertLess(trade["net_pnl"], trade["gross_pnl"])

    def test_net_metrics_include_loss_and_drawdown(self):
        trades = [
            {"net_pnl": 100, "net_return_pct": 2, "holding_sessions": 3, "charges": 10},
            {"net_pnl": -50, "net_return_pct": -1, "holding_sessions": 5, "charges": 10},
        ]
        result = performance(trades, 10_000)
        self.assertEqual(result["win_rate_pct"], 50)
        self.assertEqual(result["profit_factor"], 2)
        self.assertGreater(result["max_drawdown_pct"], 0)
        self.assertEqual(result["total_charges"], 20)

    def test_ten_percent_allocation_limits_each_position(self):
        dates = pd.bdate_range("2026-01-05", periods=5)
        future = pd.DataFrame({"Open": [100] * 5, "High": [110] * 5,
                               "Low": [96] * 5, "Close": [104] * 5}, index=dates)
        signal = {"symbol": "TEST", "date": "2026-01-02", "stop": 95, "score": 96}
        trade = simulate_trade(signal, future, 30_000, 15, 10, allocation_pct=10)
        self.assertLessEqual(trade["quantity"] * trade["entry"] * 1.0015, 3_000)

    def test_equal_capital_variant_skips_underfilled_slot(self):
        dates = pd.bdate_range("2026-01-05", periods=5)
        future = pd.DataFrame({"Open": [100] * 5, "High": [102] * 5,
                               "Low": [96] * 5, "Close": [100] * 5}, index=dates)
        signal = {"symbol": "TEST", "date": "2026-01-02", "stop": 95, "score": 98}
        self.assertIsNone(simulate_trade(signal, future, 30_000, 15, 10,
                                         allocation_pct=20, risk_pct=.2,
                                         require_full_allocation=True))

    def test_basket_uses_only_top_five_above_95(self):
        symbols = ["A", "B", "C", "D", "E", "F"]
        nifty = history(230)
        future_history = history(236)
        scores = dict(zip(symbols, [100, 99, 98, 97, 95, 94]))
        def fake_analyse(symbol, previous, benchmark):
            return {"symbol": symbol, "date": str(previous.index[-1].date()),
                    "stop": float(previous["Close"].iloc[-1]) - 5,
                    "score": scores[symbol], "eligible": True,
                    "relative_10d_pct": 1, "volume_x": 2}
        with patch("backtest.yf.download", return_value=nifty), \
             patch("backtest.download_batch", side_effect=lambda batch, period: {s: future_history for s in batch}), \
             patch("backtest.analyse", side_effect=fake_analyse):
            summary, trades = run_backtest(symbols, weeks=1, initial_capital=30_000,
                                           mode="basket", allocation_pct=10)
        self.assertEqual(len(trades), 5)
        self.assertEqual({row["symbol"] for row in trades}, set(symbols[:5]))
        self.assertEqual(summary["metrics"]["basket_weeks"], 1)
        self.assertEqual(summary["assumptions"]["allocation_pct_per_stock"], 10)

    def test_optimized_backtest_uses_portfolio_constraints(self):
        nifty = history(230)
        stock = history(236)
        def fake_analyse(symbol, previous, benchmark):
            close = float(previous.Close.iloc[-1])
            return {"symbol": symbol, "date": str(previous.index[-1].date()),
                "close": close, "stop": close - 5, "target_1r": close + 5,
                "target_2r": close + 10, "score": 98, "eligible": True,
                "relative_10d_pct": 1, "volume_x": 2}
        constituents = pd.DataFrame({"Symbol": ["AAA", "BBB"], "Industry": ["A", "B"]})
        with patch("backtest.yf.download", return_value=nifty), \
             patch("backtest.download_batch", return_value={"AAA": stock, "BBB": stock.copy()}), \
             patch("backtest.constituent_frame", return_value=constituents), \
             patch("backtest.analyse", side_effect=fake_analyse):
            summary, trades = run_backtest(["AAA", "BBB"], weeks=1,
                initial_capital=30_000, mode="optimized", allocation_pct=50,
                max_positions=2)
        self.assertEqual(summary["mode"], "optimized")
        self.assertEqual(summary["assumptions"]["max_portfolio_risk_pct"], 1)
        self.assertLessEqual(len(trades), 1)
        if trades:
            self.assertLessEqual(trades[0]["quantity"] * (trades[0]["entry"] - trades[0]["stop"]), 150)

    def test_portfolio_comparison_modes_run_on_same_dated_data(self):
        nifty = history(230)
        stock = history(236)
        constituents = pd.DataFrame({"Symbol": ["AAA", "BBB"], "Industry": ["A", "B"]})
        def fake_analyse(symbol, previous, benchmark):
            return {"symbol": symbol, "date": str(previous.index[-1].date()),
                "stop": float(previous.Close.iloc[-1]) - 5, "score": 98,
                "eligible": True, "relative_10d_pct": 1, "volume_x": 2}
        for mode in ("basket", "equal_capital", "risk_weighted", "diversified", "regime_filtered"):
            with self.subTest(mode=mode), patch("backtest.yf.download", return_value=nifty), \
                 patch("backtest.download_batch", return_value={"AAA": stock, "BBB": stock.copy()}), \
                 patch("backtest.constituent_frame", return_value=constituents), \
                 patch("backtest.analyse", side_effect=fake_analyse):
                summary, trades = run_backtest(["AAA", "BBB"], weeks=1,
                    initial_capital=30_000, mode=mode, allocation_pct=50,
                    max_positions=2)
            self.assertEqual(summary["mode"], mode)
            self.assertEqual(summary["assumptions"]["max_portfolio_risk_pct"], 1)
            self.assertLessEqual(len(trades), 2)
            if mode == "diversified":
                self.assertLessEqual(len(trades), 1)


if __name__ == "__main__":
    unittest.main()
