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

    def test_zero_stop_is_replaced_but_valid_strategy_stop_is_kept(self):
        fallback_stop, _ = build_position_risk_levels(
            entry_price=100.0,
            stop_loss_pct=5.0,
            take_profit_pct=15.0,
            candidate_stop=0.0,
        )
        strategy_stop, _ = build_position_risk_levels(
            entry_price=100.0,
            stop_loss_pct=5.0,
            take_profit_pct=15.0,
            candidate_stop=92.0,
        )

        self.assertEqual(fallback_stop, 95.0)
        self.assertEqual(strategy_stop, 92.0)


if __name__ == "__main__":
    unittest.main()
