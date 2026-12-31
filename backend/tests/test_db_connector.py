import unittest
from unittest.mock import MagicMock

from services.db_connector import DBConnector


class VirtualTradePersistenceTests(unittest.TestCase):
    def setUp(self):
        self.connector = DBConnector.__new__(DBConnector)
        self.connector.db = MagicMock()

    def test_virtual_trade_persists_normalized_ticker(self):
        self.connector.add_virtual_trade({"ticker": " aapl ", "quantity": 1})

        payload = self.connector.db.collection.return_value.add.call_args.args[0]
        self.assertEqual(payload["ticker"], "AAPL")

    def test_virtual_trade_rejects_missing_ticker(self):
        with self.assertRaisesRegex(ValueError, "requires a ticker"):
            self.connector.add_virtual_trade({"quantity": 1})

    def test_virtual_portfolio_excludes_positions_before_reporting_start(self):
        old_doc = MagicMock()
        old_doc.to_dict.return_value = {"Ticker": "OLD", "PurchaseDate": "2026-09-09"}
        current_doc = MagicMock()
        current_doc.to_dict.return_value = {"Ticker": "NEW", "PurchaseDate": "2026-09-10"}
        self.connector.db.collection.return_value.stream.return_value = [old_doc, current_doc]

        portfolio = self.connector.get_virtual_portfolio()

        self.assertEqual([item["Ticker"] for item in portfolio], ["NEW"])

    def test_virtual_history_excludes_trades_entered_before_reporting_start(self):
        old_doc = MagicMock()
        old_doc.to_dict.return_value = {"ticker": "OLD", "entry_date": "2026-09-09"}
        current_doc = MagicMock()
        current_doc.to_dict.return_value = {"ticker": "NEW", "entry_date": "2026-09-10"}
        self.connector.db.collection.return_value.stream.return_value = [old_doc, current_doc]

        history = self.connector.get_virtual_trade_history()

        self.assertEqual([item["ticker"] for item in history], ["NEW"])

    def test_virtual_trade_sanitizes_nonfinite_floats(self):
        self.connector.add_virtual_trade(
            {
                "ticker": "NVDA",
                "entry_price": float("nan"),
                "exit_price": float("inf"),
                "profit_loss": float("-inf"),
                "quantity": 2,
            }
        )
        payload = self.connector.db.collection.return_value.add.call_args.args[0]
        self.assertEqual(payload["entry_price"], 0.0)
        self.assertEqual(payload["exit_price"], 0.0)
        self.assertEqual(payload["profit_loss"], 0.0)

    def test_save_scan_results_chunks_batches_under_firestore_limit(self):
        batches = []
        def make_batch():
            b = MagicMock()
            batches.append(b)
            return b
        self.connector.db.batch.side_effect = make_batch

        results = [{"ticker": f"T{i}"} for i in range(520)]
        self.connector.save_scan_results(results, "2026-09-10 09:00:00")

        self.assertGreaterEqual(len(batches), 2)
        for batch in batches:
            batch.commit.assert_called_once()
            self.assertLessEqual(batch.set.call_count, 450)


if __name__ == "__main__":
    unittest.main()
