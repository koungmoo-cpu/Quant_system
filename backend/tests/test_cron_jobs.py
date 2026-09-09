import asyncio
import unittest
from unittest.mock import patch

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


if __name__ == "__main__":
    unittest.main()
