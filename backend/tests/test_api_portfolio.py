import asyncio
import unittest
from unittest.mock import MagicMock, patch

import pandas as pd
from fastapi import HTTPException

import main
from services.notifier import send_discord_alert


class PortfolioApiTests(unittest.TestCase):
    @patch("main.yf.download")
    @patch.object(main, "db")
    def test_get_virtual_portfolio_single_ticker_dataframe_no_name_error(self, mock_db, mock_download):
        mock_db.get_virtual_portfolio.return_value = [
            {"Ticker": "NVDA", "Quantity": 10, "AvgPrice": 100.0, "PurchaseDate": "2026-09-10"}
        ]
        mock_download.return_value = pd.DataFrame(
            [[110.0], [115.0], [120.0]],
            columns=pd.MultiIndex.from_tuples([("Close", "NVDA")]),
        )

        items = asyncio.run(main.get_virtual_portfolio())

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["CurrentPrice"], 120.0)
        self.assertEqual(items[0]["trailingStop"], 115.0)

    @patch("main.yf.download")
    @patch.object(main, "db")
    def test_get_portfolio_single_ticker_dataframe_no_name_error(self, mock_db, mock_download):
        mock_db.get_portfolio.return_value = [
            {"Ticker": "AAPL", "Quantity": 5, "AvgPrice": 200.0, "PurchaseDate": "2026-09-10"}
        ]
        mock_download.return_value = pd.DataFrame(
            [[210.0], [220.0]],
            columns=pd.MultiIndex.from_tuples([("Close", "AAPL")]),
        )

        result = asyncio.run(main.get_portfolio())

        self.assertEqual(result["portfolio"][0]["CurrentPrice"], 220.0)
        self.assertEqual(result["portfolio"][0]["trailingStop"], 215.0)

    @patch.object(main, "db")
    def test_close_portfolio_preserves_404_instead_of_500(self, mock_db):
        mock_db.db = MagicMock()
        mock_db.db.collection.return_value.stream.return_value = []
        req = main.PortfolioCloseReq(
            ticker="MISSING",
            sell_price=100.0,
            sell_quantity=1,
            exit_reason="Manual",
            strategy="VCP",
        )

        with self.assertRaises(HTTPException) as raised:
            asyncio.run(main.close_portfolio(req))

        self.assertEqual(raised.exception.status_code, 404)

    @patch.object(main, "market_fetcher")
    @patch.object(main, "db")
    def test_close_virtual_position_does_not_record_trade_if_portfolio_update_fails(
        self, mock_db, mock_fetcher
    ):
        mock_db.get_virtual_portfolio.return_value = [
            {"Ticker": "NVDA", "Quantity": 10, "AvgPrice": 100.0, "PurchaseDate": "2026-09-10"}
        ]
        mock_fetcher.get_historical_prices.return_value = {"SPY": 500.0, "QQQ": 400.0}
        mock_db.update_virtual_portfolio_item.return_value = "error: firestore timeout"
        req = main.VirtualCloseReq(
            ticker="nvda",
            sell_price=110.0,
            sell_quantity=5,
            exit_reason="Manual",
            strategy="VCP",
        )

        with self.assertRaises(HTTPException) as raised:
            asyncio.run(main.close_virtual_position(req))

        self.assertEqual(raised.exception.status_code, 500)
        mock_db.add_virtual_trade.assert_not_called()

    @patch.dict("os.environ", {"DISCORD_WEBHOOK_URL": "https://discord.test/webhook"})
    @patch("services.notifier.requests.post")
    def test_discord_alert_uses_explicit_timeout(self, mock_post):
        mock_post.return_value.raise_for_status.return_value = None
        send_discord_alert("Title", "Body")
        mock_post.assert_called_once()
        self.assertEqual(mock_post.call_args.kwargs.get("timeout"), 10)


if __name__ == "__main__":
    unittest.main()
