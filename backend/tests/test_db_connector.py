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


if __name__ == "__main__":
    unittest.main()
