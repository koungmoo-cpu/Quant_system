import unittest
from datetime import datetime
from unittest.mock import patch

import pandas as pd
import pytz

from virtual_trading_loop import execute_virtual_trading_cycle


class FakeVirtualDB:
    def __init__(
        self,
        *,
        stop_price=0.0,
        is_half_sold=False,
        auto_buy_enabled=False,
        auto_sell_enabled=True,
        min_factor_score=8,
        portfolio=None,
        setups=None,
    ):
        self.position_updates = []
        self.portfolio_updates = []
        self.trades = []
        self.stop_price = stop_price
        self.is_half_sold = is_half_sold
        self.auto_buy_enabled = auto_buy_enabled
        self.auto_sell_enabled = auto_sell_enabled
        self.min_factor_score = min_factor_score
        self.portfolio = portfolio
        self.setups = setups or []

    def get_risk_rules(self):
        return {
            "auto_buy_enabled": self.auto_buy_enabled,
            "auto_sell_enabled": self.auto_sell_enabled,
            "min_factor_score": self.min_factor_score,
            "stop_loss_pct": 5.0,
            "take_profit_pct": 15.0,
            "trailing_stop_pct": 70.0,
            "max_positions": 100,
            "fixed_position_amount": 3000.0,
        }

    def get_virtual_portfolio(self):
        if self.portfolio is not None:
            return self.portfolio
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

    def get_latest_detected_setups(self):
        return {
            "last_scanned_at": datetime.now(pytz.timezone("Asia/Seoul")).isoformat(),
            "items": self.setups,
        }

    def update_virtual_portfolio_item(self, **data):
        self.portfolio_updates.append(data)
        return "success"

    def add_virtual_trade(self, trade):
        self.trades.append(trade)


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

    @patch("virtual_trading_loop.yf.download")
    def test_both_unchecked_prevent_all_automatic_trades(self, mock_download):
        fake_db = FakeVirtualDB(
            auto_buy_enabled=False,
            auto_sell_enabled=False,
            stop_price=110.0,
            setups=[{"ticker": "BUY", "signal": "BUY", "score": 20, "currentPrice": 100.0}],
        )

        result = execute_virtual_trading_cycle(fake_db)

        self.assertEqual(result["status"], "success")
        mock_download.assert_not_called()
        self.assertEqual(fake_db.position_updates, [])
        self.assertEqual(fake_db.portfolio_updates, [])
        self.assertEqual(fake_db.trades, [])

    @patch("services.notifier.send_trade_alert")
    @patch("virtual_trading_loop.yf.download")
    def test_auto_buy_uses_configured_score_threshold(self, mock_download, _mock_alert):
        benchmarks = pd.DataFrame(
            [[500.0, 400.0]],
            columns=pd.MultiIndex.from_tuples([("Close", "SPY"), ("Close", "QQQ")]),
        )
        mock_download.return_value = benchmarks
        candidate = {
            "ticker": "AAA",
            "name": "AAA Corp",
            "signal": "BUY",
            "score": 13,
            "currentPrice": 100.0,
            "stop_loss": 95.0,
        }
        blocked_db = FakeVirtualDB(
            auto_buy_enabled=True,
            auto_sell_enabled=False,
            min_factor_score=14,
            portfolio=[],
            setups=[candidate],
        )
        allowed_db = FakeVirtualDB(
            auto_buy_enabled=True,
            auto_sell_enabled=False,
            min_factor_score=13,
            portfolio=[],
            setups=[candidate],
        )

        execute_virtual_trading_cycle(blocked_db)
        execute_virtual_trading_cycle(allowed_db)

        self.assertEqual(blocked_db.portfolio_updates, [])
        self.assertEqual(len(allowed_db.portfolio_updates), 1)
        self.assertEqual(allowed_db.portfolio_updates[0]["quantity"], 30)


if __name__ == "__main__":
    unittest.main()
