"""외부 데이터나 저장소에 의존하지 않는 가상매매 규칙."""

from math import isfinite


def build_position_risk_levels(
    *,
    entry_price: float,
    stop_loss_pct: float,
    take_profit_pct: float,
    candidate_stop: float | None = None,
) -> tuple[float, float]:
    """진입가를 기준으로 유효한 초기 손절가와 1차 목표가를 반환한다."""
    if entry_price <= 0:
        raise ValueError("entry_price must be positive")

    default_stop = entry_price * (1 - stop_loss_pct / 100.0)
    if candidate_stop is not None and isfinite(float(candidate_stop)) and 0 < float(candidate_stop) < entry_price:
        # 전략 손절가가 최대 손절 한도(stop_loss_pct)보다 더 아래라면 한도선(default_stop)으로 상향 보호한다.
        stop_price = max(default_stop, float(candidate_stop))
    else:
        stop_price = default_stop
    target_price = entry_price * (1 + take_profit_pct / 100.0)
    return stop_price, target_price


class TrailingStopSystem:
    def __init__(
        self,
        entry_price: float,
        quantity: int,
        take_profit_pct: float = 15.0,
        trailing_stop_pct: float = 70.0,
        profit_protect_trigger_pct: float = 8.0,
        profit_protect_keep_pct: float = 50.0,
    ):
        if entry_price <= 0:
            raise ValueError("entry_price must be positive")
        if quantity <= 0:
            raise ValueError("quantity must be positive")
        self.entry_price = entry_price
        self.quantity = quantity
        self.take_profit_pct = take_profit_pct / 100.0
        self.trailing_stop_pct = trailing_stop_pct / 100.0
        # 1차 익절(예: +15%) 전이라도 일정 수익(+8% 이상) 달성 후 하락하면
        # 수익을 모두 반납하지 않도록 피크 수익의 50% 선까지 방어선을 자동 상향한다.
        self.profit_protect_trigger_pct = min(
            profit_protect_trigger_pct / 100.0,
            self.take_profit_pct * 0.6,
        )
        self.profit_protect_keep_pct = profit_protect_keep_pct / 100.0
        self.is_half_sold = False
        self.stop_price = entry_price * 0.95

    def update(self, current_price: float, high_price: float | None = None) -> str:
        """현재 가격(및 선택적 장중 고가)에 따라 HOLD, SELL_HALF 또는 SELL_ALL을 반환한다."""
        if not isfinite(current_price) or current_price <= 0:
            return "HOLD"

        peak_price = current_price
        if high_price is not None and isfinite(high_price) and high_price > current_price:
            peak_price = high_price

        profit_ratio = (current_price - self.entry_price) / self.entry_price
        peak_profit_ratio = (peak_price - self.entry_price) / self.entry_price

        if not self.is_half_sold:
            if profit_ratio >= self.take_profit_pct:
                self.is_half_sold = True
                self.stop_price = max(
                    self.stop_price,
                    self.entry_price + (peak_price - self.entry_price) * self.trailing_stop_pct,
                )
                return "SELL_HALF"

            if peak_profit_ratio >= self.profit_protect_trigger_pct:
                protected_stop = self.entry_price + (peak_price - self.entry_price) * self.profit_protect_keep_pct
                self.stop_price = max(self.stop_price, protected_stop)

            if current_price <= self.stop_price:
                return "SELL_ALL"

            return "HOLD"

        if self.is_half_sold:
            profit = peak_price - self.entry_price
            if profit > 0:
                self.stop_price = max(
                    self.stop_price,
                    self.entry_price + profit * self.trailing_stop_pct,
                )
            if current_price <= self.stop_price:
                return "SELL_ALL"

        return "HOLD"


def calculate_position_size(
    *,
    entry_price: float,
    stop_price: float,
    initial_capital: float,
    risk_per_trade_pct: float,
    available_capital: float,
) -> int:
    """손절 거리와 남은 노출 한도를 모두 만족하는 최대 정수 수량을 계산한다."""
    if entry_price <= 0 or initial_capital <= 0 or available_capital <= 0:
        return 0
    if risk_per_trade_pct <= 0:
        return 0

    risk_per_share = max(entry_price - stop_price, entry_price * 0.01)
    risk_budget = initial_capital * risk_per_trade_pct / 100.0
    qty_by_risk = int(risk_budget / risk_per_share)
    qty_by_capital = int(available_capital / entry_price)
    return max(0, min(qty_by_risk, qty_by_capital))


def calculate_fixed_position_size(
    *,
    entry_price: float,
    fixed_position_amount: float,
    available_capital: float,
) -> int:
    """고정 매수금액과 남은 노출 한도를 넘지 않는 최대 정수 수량을 반환한다."""
    if entry_price <= 0 or fixed_position_amount <= 0 or available_capital <= 0:
        return 0
    spendable = min(fixed_position_amount, available_capital)
    return max(0, int(spendable / entry_price))
