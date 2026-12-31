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


    @patch("services.notifier.send_trade_alert")
    @patch("virtual_trading_loop.yf.download")
    def test_invalid_quotes_preserve_holdings_without_fake_exit(self, download, alert):
        for quote in (None, float("nan"), float("inf"), 0.0, -1.0):
            with self.subTest(quote=quote):
                download.return_value = pd.DataFrame() if quote is None else pd.DataFrame({"Close": [quote]})
                db = FakeVirtualDB(stop_price=110.0, is_half_sold=True)
                execute_virtual_trading_cycle(db)
                self.assertEqual(db.trades, [])
                self.assertEqual(db.position_updates, [])
                self.assertEqual(db.portfolio_updates, [])
        alert.assert_not_called()

    @patch("services.notifier.send_trade_alert")
    @patch("virtual_trading_loop.yf.download")
    def test_partial_exit_persists_profit_protection_for_next_cycle(self, download, alert):
        download.return_value = pd.DataFrame(
            [[115.0]], columns=pd.MultiIndex.from_tuples([("Close", "AAA")])
        )
        db = FakeVirtualDB()
        execute_virtual_trading_cycle(db)
        self.assertEqual(len(db.trades), 1)
        self.assertEqual(db.trades[0]["quantity"], 5)
        self.assertAlmostEqual(db.portfolio_updates[0]["stop_price"], 110.5)
        self.assertTrue(db.portfolio_updates[0]["is_half_sold"])
        alert.assert_called_once()

    @patch("services.notifier.send_trade_alert")
    @patch("virtual_trading_loop.yf.download")
    def test_unavailable_position_still_occupies_slot_and_cannot_be_rebought(self, download, alert):
        download.return_value = pd.DataFrame()
        db = FakeVirtualDB(auto_buy_enabled=True, setups=[{
            "ticker": "AAA", "signal": "BUY", "score": 20, "currentPrice": 100.0,
        }])
        execute_virtual_trading_cycle(db)
        self.assertEqual(db.portfolio_updates, [])
        alert.assert_not_called()

    @patch("services.notifier.send_trade_alert")
    @patch("virtual_trading_loop.yf.download")
    def test_nonfinite_entry_price_cannot_create_position(self, download, alert):
        download.return_value = pd.DataFrame()
        for quote in (float("nan"), float("inf")):
            with self.subTest(quote=quote):
                db = FakeVirtualDB(auto_buy_enabled=True, auto_sell_enabled=False,
                    portfolio=[], setups=[{
                        "ticker": "AAA", "signal": "BUY", "score": 20, "currentPrice": quote,
                    }])
                execute_virtual_trading_cycle(db)
                self.assertEqual(db.portfolio_updates, [])
        alert.assert_not_called()

    @patch("services.notifier.send_trade_alert")
    @patch("virtual_trading_loop.yf.download")
    def test_duplicate_candidate_tickers_are_only_bought_once_per_cycle(self, download, alert):
        download.return_value = pd.DataFrame(
            [[500.0, 400.0]],
            columns=pd.MultiIndex.from_tuples([("Close", "SPY"), ("Close", "QQQ")]),
        )
        db = FakeVirtualDB(
            auto_buy_enabled=True,
            auto_sell_enabled=False,
            portfolio=[],
            setups=[
                {"ticker": "aaa", "signal": "BUY", "score": 18, "currentPrice": 100.0},
                {"ticker": "AAA", "signal": "BUY", "score": 16, "currentPrice": 100.0},
            ],
        )
        execute_virtual_trading_cycle(db)
        self.assertEqual(len(db.portfolio_updates), 1)
        self.assertEqual(db.portfolio_updates[0]["ticker"], "AAA")
        alert.assert_called_once()

    @patch("services.notifier.send_trade_alert")
    @patch("virtual_trading_loop.yf.download")
    def test_failed_sell_portfolio_update_skips_trade_history_and_alert(self, download, alert):
        download.return_value = pd.DataFrame(
            [[90.0]], columns=pd.MultiIndex.from_tuples([("Close", "AAA")])
        )
        db = FakeVirtualDB()
        db.update_virtual_portfolio_item = lambda **data: "error: write failed"
        execute_virtual_trading_cycle(db)
        self.assertEqual(db.trades, [])
        alert.assert_not_called()

    @patch("services.notifier.send_trade_alert")
    @patch("virtual_trading_loop.yf.download")
    def test_partial_nan_in_multi_ticker_download_still_evaluates_valid_ticker(self, download, alert):
        holdings = pd.DataFrame(
            [[float("nan"), 90.0]],
            columns=pd.MultiIndex.from_tuples([("Close", "BAD"), ("Close", "GOOD")]),
        )
        benchmarks = pd.DataFrame(
            [[500.0, 400.0]],
            columns=pd.MultiIndex.from_tuples([("Close", "SPY"), ("Close", "QQQ")]),
        )
        download.side_effect = [holdings, benchmarks]
        db = FakeVirtualDB(
            portfolio=[
                {"Ticker": "BAD", "Quantity": 10, "AvgPrice": 100.0, "PurchaseDate": "2026-09-10"},
                {"Ticker": "GOOD", "Quantity": 10, "AvgPrice": 100.0, "PurchaseDate": "2026-09-10"},
            ]
        )
        execute_virtual_trading_cycle(db)
        self.assertEqual(len(db.trades), 1)
        self.assertEqual(db.trades[0]["ticker"], "GOOD")
        alert.assert_called_once()

    def test_cycle_skips_when_lock_is_already_held(self):
        db = FakeVirtualDB()
        db.acquire_virtual_cycle_lock = lambda: None
        result = execute_virtual_trading_cycle(db)
        self.assertEqual(result, {"status": "skipped", "reason": "cycle_locked"})

    @patch("services.notifier.send_trade_alert")
    @patch("virtual_trading_loop.yf.download")
    def test_legacy_wide_stop_is_tightened_to_stop_loss_pct_limit(self, download, alert):
        holdings = pd.DataFrame(
            [[94.0, 96.0]],
            columns=pd.MultiIndex.from_tuples([("Close", "AAA"), ("High", "AAA")]),
        )
        benchmarks = pd.DataFrame(
            [[500.0, 400.0]],
            columns=pd.MultiIndex.from_tuples([("Close", "SPY"), ("Close", "QQQ")]),
        )
        download.side_effect = [holdings, benchmarks]
        # 기존에 -15%(85.0)로 저장돼 있던 포지션도 최대 손절 한도 5%(95.0)로 보정되어 94.0에서 즉시 손절된다.
        db = FakeVirtualDB(stop_price=85.0, is_half_sold=False)
        execute_virtual_trading_cycle(db)
        self.assertEqual(len(db.trades), 1)
        self.assertEqual(db.trades[0]["exit_reason"], "Stop_Loss")
        self.assertEqual(db.trades[0]["exit_price"], 94.0)
        alert.assert_called_once()

    @patch("services.notifier.send_trade_alert")
    @patch("virtual_trading_loop.yf.download")
    def test_intraday_high_watermark_protects_peak_profit_on_half_sold_position(self, download, alert):
        holdings = pd.DataFrame(
            [[120.0, 130.0]],
            columns=pd.MultiIndex.from_tuples([("Close", "AAA"), ("High", "AAA")]),
        )
        benchmarks = pd.DataFrame(
            [[500.0, 400.0]],
            columns=pd.MultiIndex.from_tuples([("Close", "SPY"), ("Close", "QQQ")]),
        )
        download.side_effect = [holdings, benchmarks]
        db = FakeVirtualDB(stop_price=110.5, is_half_sold=True)
        execute_virtual_trading_cycle(db)
        self.assertEqual(len(db.trades), 1)
        self.assertEqual(db.trades[0]["exit_reason"], "Trailing_Stop")
        self.assertEqual(db.trades[0]["exit_price"], 120.0)
        alert.assert_called_once()

    @patch("services.notifier.send_trade_alert")
    @patch("virtual_trading_loop.yf.download")
    def test_auto_buy_includes_bollinger_and_pullback_and_preserves_strategy(self, download, alert):
        download.return_value = pd.DataFrame(
            [[500.0, 400.0]],
            columns=pd.MultiIndex.from_tuples([("Close", "SPY"), ("Close", "QQQ")]),
        )
        db = FakeVirtualDB(
            auto_buy_enabled=True,
            auto_sell_enabled=False,
            portfolio=[],
            setups=[
                {
                    "ticker": "BBX",
                    "signal": "BUY",
                    "score": 16,
                    "currentPrice": 100.0,
                    "strategy": "Bollinger Band - Squeeze Breakout",
                    "stop_loss": 96.0,
                },
                {
                    "ticker": "PBX",
                    "signal": "BUY",
                    "score": 14,
                    "currentPrice": 100.0,
                    "strategy": "Minervini-inspired Pullback Bounce",
                    "stop_loss": 95.0,
                },
            ],
        )
        execute_virtual_trading_cycle(db)
        strategies = {item["ticker"]: item["strategy"] for item in db.portfolio_updates}
        self.assertEqual(
            strategies,
            {
                "BBX": "Bollinger Band - Squeeze Breakout",
                "PBX": "Minervini-inspired Pullback Bounce",
            },
        )
        self.assertEqual(alert.call_count, 2)

    @patch("services.notifier.send_trade_alert")
    @patch("virtual_trading_loop.yf.download")
    def test_pre_take_profit_winner_locks_profit_and_sells_on_pullback(self, download, alert):
        # 1차 익절(15%) 전이지만 +14%까지 상승했던 종목이 +6.5%(방어선 107.0 이하)로 밀리면 수익 보전 매도
        holdings = pd.DataFrame(
            [[106.5, 114.0]],
            columns=pd.MultiIndex.from_tuples([("Close", "AAA"), ("High", "AAA")]),
        )
        benchmarks = pd.DataFrame(
            [[500.0, 400.0]],
            columns=pd.MultiIndex.from_tuples([("Close", "SPY"), ("Close", "QQQ")]),
        )
        download.side_effect = [holdings, benchmarks]
        db = FakeVirtualDB(stop_price=95.0, is_half_sold=False)
        execute_virtual_trading_cycle(db)
        self.assertEqual(len(db.trades), 1)
        self.assertEqual(db.trades[0]["exit_reason"], "Trailing_Stop")
        self.assertEqual(db.trades[0]["exit_price"], 106.5)
        self.assertGreater(db.trades[0]["profit_loss"], 0)
        alert.assert_called_once()



if __name__ == "__main__":
    unittest.main()
