import unittest

from services.trading_rules import (
    TrailingStopSystem,
    build_position_risk_levels,
    calculate_fixed_position_size,
    calculate_position_size,
)


class TrailingStopSystemTests(unittest.TestCase):
    def test_initial_stop_loss(self):
        system = TrailingStopSystem(100.0, 10)
        self.assertEqual(system.update(95.0), "SELL_ALL")

    def test_strategy_stop_is_honored_before_five_percent_loss(self):
        system = TrailingStopSystem(100.0, 10)
        system.stop_price = 98.0

        self.assertEqual(system.update(97.9), "SELL_ALL")

    def test_take_profit_then_trailing_stop(self):
        system = TrailingStopSystem(100.0, 10)
        self.assertEqual(system.update(115.0), "SELL_HALF")
        self.assertTrue(system.is_half_sold)
        self.assertEqual(system.update(120.0), "HOLD")
        self.assertAlmostEqual(system.stop_price, 114.0)
        self.assertEqual(system.update(113.0), "SELL_ALL")


    def test_partial_exit_immediately_protects_seventy_percent_of_profit(self):
        system = TrailingStopSystem(100.0, 10)
        self.assertEqual(system.update(115.0), "SELL_HALF")
        self.assertAlmostEqual(system.stop_price, 110.5)
        self.assertEqual(system.update(110.5), "SELL_ALL")

    def test_invalid_quotes_do_not_change_trailing_state(self):
        for price in (float("nan"), float("inf"), -float("inf"), 0.0, -1.0):
            with self.subTest(price=price):
                system = TrailingStopSystem(100.0, 10)
                system.is_half_sold = True
                system.stop_price = 110.5
                self.assertEqual(system.update(price), "HOLD")
                self.assertEqual(system.stop_price, 110.5)

    def test_intraday_high_raises_trailing_watermark_and_protects_peak_profit(self):
        system = TrailingStopSystem(100.0, 10)
        system.is_half_sold = True
        system.stop_price = 110.5
        # 장중 고가 130(+30%) 도달 시 트레일링 방어선이 121(+21%)로 상향되고,
        # 현재가 120(+20%)이 방어선 이하이므로 즉시 SELL_ALL로 수익을 보전한다.
        self.assertEqual(system.update(120.0, high_price=130.0), "SELL_ALL")
        self.assertAlmostEqual(system.stop_price, 121.0)

    def test_pre_take_profit_gain_raises_stop_and_locks_profit_on_pullback(self):
        system = TrailingStopSystem(100.0, 10)
        # +12% 상승(1차 익절 15% 미만) 시 고점 수익의 50%인 106.0(+6%)까지 방어선 상향
        self.assertEqual(system.update(112.0), "HOLD")
        self.assertFalse(system.is_half_sold)
        self.assertAlmostEqual(system.stop_price, 106.0)
        # 이후 106.0 이하로 하락하면 손실 전환 전 수익 구간에서 전량 매도
        self.assertEqual(system.update(105.5), "SELL_ALL")



class PositionSizingTests(unittest.TestCase):
    def test_fixed_position_amount_uses_whole_shares_without_exceeding_limit(self):
        quantity = calculate_fixed_position_size(
            entry_price=263.49,
            fixed_position_amount=3000.0,
            available_capital=10_000.0,
        )

        self.assertEqual(quantity, 11)
        self.assertLessEqual(quantity * 263.49, 3000.0)

    def test_fixed_position_amount_respects_remaining_exposure(self):
        quantity = calculate_fixed_position_size(
            entry_price=100.0,
            fixed_position_amount=3000.0,
            available_capital=1250.0,
        )

        self.assertEqual(quantity, 12)

    def test_position_is_limited_by_risk_budget(self):
        quantity = calculate_position_size(
            entry_price=100.0,
            stop_price=95.0,
            initial_capital=100_000.0,
            risk_per_trade_pct=1.0,
            available_capital=100_000.0,
        )
        self.assertEqual(quantity, 200)

    def test_position_is_limited_by_available_capital(self):
        quantity = calculate_position_size(
            entry_price=100.0,
            stop_price=99.0,
            initial_capital=100_000.0,
            risk_per_trade_pct=1.0,
            available_capital=5_000.0,
        )
        self.assertEqual(quantity, 50)

    def test_invalid_price_returns_zero(self):
        self.assertEqual(
            calculate_position_size(
                entry_price=0.0,
                stop_price=0.0,
                initial_capital=100_000.0,
                risk_per_trade_pct=1.0,
                available_capital=5_000.0,
            ),
            0,
        )


class PositionRiskLevelTests(unittest.TestCase):
    def test_missing_levels_are_created_from_risk_rules(self):
        stop_price, target_price = build_position_risk_levels(
            entry_price=100.0,
            stop_loss_pct=5.0,
            take_profit_pct=15.0,
        )

        self.assertEqual(stop_price, 95.0)
        self.assertAlmostEqual(target_price, 115.0)

    def test_zero_stop_is_replaced_and_wide_stop_is_capped_by_stop_loss_pct(self):
        fallback_stop, _ = build_position_risk_levels(
            entry_price=100.0,
            stop_loss_pct=5.0,
            take_profit_pct=15.0,
            candidate_stop=0.0,
        )
        tight_strategy_stop, _ = build_position_risk_levels(
            entry_price=100.0,
            stop_loss_pct=5.0,
            take_profit_pct=15.0,
            candidate_stop=97.0,
        )
        wide_strategy_stop, _ = build_position_risk_levels(
            entry_price=100.0,
            stop_loss_pct=5.0,
            take_profit_pct=15.0,
            candidate_stop=85.0,
        )

        self.assertEqual(fallback_stop, 95.0)
        self.assertEqual(tight_strategy_stop, 97.0)
        self.assertEqual(wide_strategy_stop, 95.0)


if __name__ == "__main__":
    unittest.main()
