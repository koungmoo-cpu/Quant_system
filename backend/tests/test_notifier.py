import unittest

from services.notifier import build_trade_alert


class TradeAlertTests(unittest.TestCase):
    def test_buy_alert_contains_requested_trade_information(self):
        alert = build_trade_alert(
            side="BUY",
            ticker="NVDA",
            company_name="NVIDIA Corporation",
            price=120.5,
            quantity=10,
            strategy="Minervini - VCP",
            reason="Trend Template 및 VCP 피벗 돌파",
            target_price=138.575,
            stop_price=114.0,
        )

        fields = {field["name"]: field["value"] for field in alert["fields"]}
        self.assertEqual(fields["회사"], "NVIDIA Corporation (NVDA)")
        self.assertEqual(fields["매수가"], "$120.50")
        self.assertEqual(fields["총 매수금액"], "$1,205.00")
        self.assertEqual(fields["매수 조건"], "Trend Template 및 VCP 피벗 돌파")
        self.assertEqual(fields["목표가"], "$138.57")
        self.assertEqual(fields["손절가"], "$114.00")

    def test_sell_alert_contains_execution_and_profit_information(self):
        alert = build_trade_alert(
            side="SELL",
            ticker="NVDA",
            company_name="NVIDIA Corporation",
            price=138.0,
            quantity=5,
            strategy="Minervini - VCP",
            reason="목표가 도달에 따른 50% 익절",
            profit_loss=87.5,
            profit_rate=14.52,
            remaining_quantity=5,
        )

        fields = {field["name"]: field["value"] for field in alert["fields"]}
        self.assertEqual(fields["매도가"], "$138.00")
        self.assertEqual(fields["총 매도금액"], "$690.00")
        self.assertEqual(fields["잔여 수량"], "5주")
        self.assertIn("+87.50", fields["실현 손익"])

    def test_non_trade_alert_type_is_rejected(self):
        with self.assertRaises(ValueError):
            build_trade_alert(
                side="SCAN",
                ticker="NVDA",
                company_name=None,
                price=0,
                quantity=0,
                strategy="",
                reason="scanner result",
            )


if __name__ == "__main__":
    unittest.main()
