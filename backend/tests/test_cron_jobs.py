import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException

import main


class CronJobTests(unittest.TestCase):
    @patch("services.market_data.MarketDataFetcher")
    @patch.object(main, "cron_scan_sp500")
    @patch.object(main, "db")
    def test_daily_scan_updates_market_and_persists_full_scan(
        self,
        mock_db,
        mock_full_scan,
        mock_fetcher_class,
    ):
        mock_fetcher_class.return_value.evaluate_market_trend.return_value = ("Green", 80)
        mock_full_scan.return_value = {
            "status": "success",
            "data": {
                "last_scanned_at": "2026-09-10 05:15:00",
                "items": [
                    {"ticker": "AAA", "signal": "BUY", "score": 16},
                    {"ticker": "BBB", "signal": "WATCH", "score": 18},
                ],
            },
        }

        result = asyncio.run(main.cron_daily_scan())

        mock_db.update_market_status.assert_called_once()
        mock_full_scan.assert_called_once_with()
        self.assertEqual(result["found"], 1)
        self.assertEqual(result["last_scanned_at"], "2026-09-10 05:15:00")
        self.assertEqual(result["market_status"], "Green")

    @patch.object(main, "scan_universe", side_effect=RuntimeError("scan failed"))
    def test_full_scan_returns_http_error_when_scan_fails(self, _mock_scan):
        with self.assertRaises(HTTPException) as raised:
            main.cron_scan_sp500()

        self.assertEqual(raised.exception.status_code, 500)

    @patch("virtual_trading_loop.execute_virtual_trading_cycle")
    @patch("yfinance.Ticker")
    @patch.object(main, "get_portfolio", new_callable=AsyncMock)
    @patch.object(main, "db")
    def test_intraday_scan_recalculates_wait_watch_and_buy_states(
        self,
        mock_db,
        mock_get_portfolio,
        mock_ticker,
        mock_virtual_cycle,
    ):
        mock_get_portfolio.return_value = {"portfolio": []}
        mock_db.get_latest_detected_setups.return_value = {
            "last_scanned_at": "2026-09-10 09:00:00",
            "items": [
                {"ticker": "UP", "signal": "WAIT", "entry_pivot": 100.0, "strategy": "Breakout"},
                {"ticker": "DOWN", "signal": "BUY", "entry_pivot": 100.0, "strategy": "Breakout"},
            ],
        }
        mock_db.get_latest_scan_results.return_value = {"results": []}
        prices = {"UP": 101.0, "DOWN": 99.0}
        mock_ticker.side_effect = lambda ticker: SimpleNamespace(
            fast_info={"lastPrice": prices[ticker]}
        )

        result = asyncio.run(main.cron_intraday_scan())

        saved = mock_db.save_detected_setups.call_args.args[0]
        signals = {item["ticker"]: item["signal"] for item in saved["items"]}
        self.assertEqual(signals, {"UP": "BUY", "DOWN": "WATCH"})
        self.assertEqual(result["alerts_sent"], 1)
        mock_virtual_cycle.assert_called_once_with(mock_db)


if __name__ == "__main__":
    unittest.main()
