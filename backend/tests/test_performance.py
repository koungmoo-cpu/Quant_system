import math
import unittest

from services.performance import PerformanceEngine


class PerformanceEngineTests(unittest.TestCase):
    def setUp(self):
        self.engine = PerformanceEngine()

    def test_mdd_anchors_peak_equity_to_initial_capital_on_first_trade_loss(self):
        trades = [
            {
                "strategy": "VCP",
                "profit_loss": -2000.0,
                "entry_date": "2026-09-10",
                "exit_date": "2026-09-15",
            },
            {
                "strategy": "VCP",
                "profit_loss": -1000.0,
                "entry_date": "2026-09-16",
                "exit_date": "2026-09-20",
            },
        ]
        result = self.engine.calculate_account_metrics(trades, initial_capital=10000.0)
        self.assertAlmostEqual(result["total_metrics"]["mdd"], 30.0)
        self.assertEqual(result["total_metrics"]["max_consecutive_losses"], 2)

    def test_does_not_mutate_input_trade_records(self):
        trades = [
            {
                "strategy": "EP",
                "profit_loss": 500.0,
                "entry_date": "2026-09-10",
                "exit_date": "2026-09-12",
            }
        ]
        snapshot = dict(trades[0])
        self.engine.calculate_account_metrics(trades, initial_capital=10000.0)
        self.assertEqual(trades[0], snapshot)

    def test_short_period_extreme_gain_produces_finite_cagr(self):
        trades = [
            {
                "strategy": "EP",
                "profit_loss": 100000.0,
                "entry_date": "2026-09-10",
                "exit_date": "2026-09-11",
            }
        ]
        result = self.engine.calculate_account_metrics(trades, initial_capital=10000.0)
        self.assertTrue(math.isfinite(result["total_metrics"]["cagr"]))
        self.assertTrue(math.isfinite(result["total_metrics"]["mdd"]))

    def test_nonfinite_or_nonpositive_initial_capital_returns_empty_metrics(self):
        trades = [
            {
                "strategy": "VCP",
                "profit_loss": 100.0,
                "entry_date": "2026-09-10",
                "exit_date": "2026-09-15",
            }
        ]
        for capital in (0.0, -1000.0, float("nan"), float("inf")):
            with self.subTest(capital=capital):
                result = self.engine.calculate_account_metrics(trades, initial_capital=capital)
                self.assertEqual(result["total_metrics"]["total_trades"], 0)

    def test_unknown_market_status_is_omitted_from_strategy_label(self):
        trades = [
            {
                "strategy": "VCP",
                "profit_loss": 250.0,
                "entry_date": "2026-09-10",
                "exit_date": "2026-09-15",
            }
        ]
        result = self.engine.calculate_account_metrics(trades, initial_capital=10000.0)
        self.assertIn("VCP", result["strategy_metrics"])
        self.assertNotIn("VCP | Unknown", result["strategy_metrics"])


if __name__ == "__main__":
    unittest.main()
