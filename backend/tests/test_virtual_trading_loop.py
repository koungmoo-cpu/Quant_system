import unittest
from unittest.mock import patch

import pandas as pd

from virtual_trading_loop import execute_virtual_trading_cycle


class FakeVirtualDB:
    def __init__(self, *, stop_price=0.0, is_half_sold=False):
        self.position_updates = []
        self.stop_price = stop_price
        self.is_half_sold = is_half_sold

    def get_risk_rules(self):
        return {
            "auto_buy_enabled": False,
            "auto_sell_enabled": True,
            "stop_loss_pct": 5.0,
            "take_profit_pct": 15.0,
            "trailing_stop_pct": 70.0,
        }

    def get_virtual_portfolio(self):
        return [{
            "Ticker": "AAA",
            "Quantity": 10,
            "AvgPrice": 100.0,
            "PurchaseDate": "2026-09-01",
            "stop_price": self.stop_price,
            "target_price": 0.0,
            "is_half_sold": self.is_half_sold,
        }]

    def update_virtual_position_state(self, ticker, **updates):
        self.position_updates.append((ticker, updates))
        return True

    def get_market_status(self):
        return {"recommended_exposure": 50}

    def get_virtual_trade_history(self):
        return []


class VirtualTradingLoopTests(unittest.TestCase):
    @patch("virtual_trading_loop.yf.download")
    def test_cycle_backfills_zero_stop_and_target(self, mock_download):
        holdings = pd.DataFrame({"Close": [100.0]})
        benchmarks = pd.DataFrame(
            [[500.0, 400.0]],
            columns=pd.MultiIndex.from_tuples([("Close", "SPY"), ("Close", "QQQ")]),
        )
        mock_download.side_effect = [holdings, benchmarks]
        fake_db = FakeVirtualDB()

        result = execute_virtual_trading_cycle(fake_db)

        self.assertEqual(result["status"], "success")
        self.assertEqual(len(fake_db.position_updates), 1)
        ticker, updates = fake_db.position_updates[0]
        self.assertEqual(ticker, "AAA")
        self.assertEqual(updates["stop_price"], 95.0)
        self.assertAlmostEqual(updates["target_price"], 115.0)

    @patch("virtual_trading_loop.yf.download")
    def test_cycle_preserves_raised_trailing_stop(self, mock_download):
        holdings = pd.DataFrame({"Close": [120.0]})
        benchmarks = pd.DataFrame(
            [[500.0, 400.0]],
            columns=pd.MultiIndex.from_tuples([("Close", "SPY"), ("Close", "QQQ")]),
        )
        mock_download.side_effect = [holdings, benchmarks]
        fake_db = FakeVirtualDB(stop_price=110.0, is_half_sold=True)

        result = execute_virtual_trading_cycle(fake_db)

        self.assertEqual(result["status"], "success")
        _, updates = fake_db.position_updates[0]
        self.assertEqual(updates["stop_price"], 114.0)


if __name__ == "__main__":
    unittest.main()
