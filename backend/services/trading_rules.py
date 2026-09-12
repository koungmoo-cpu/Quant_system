"""외부 데이터나 저장소에 의존하지 않는 가상매매 규칙."""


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
    stop_price = (
        float(candidate_stop)
        if candidate_stop is not None and 0 < float(candidate_stop) < entry_price
        else default_stop
    )
    target_price = entry_price * (1 + take_profit_pct / 100.0)
    return stop_price, target_price


class TrailingStopSystem:
    def __init__(
        self,
        entry_price: float,
        quantity: int,
        take_profit_pct: float = 15.0,
        trailing_stop_pct: float = 70.0,
    ):
        if entry_price <= 0:
            raise ValueError("entry_price must be positive")
        if quantity <= 0:
            raise ValueError("quantity must be positive")
        self.entry_price = entry_price
        self.quantity = quantity
        self.take_profit_pct = take_profit_pct / 100.0
        self.trailing_stop_pct = trailing_stop_pct / 100.0
        self.is_half_sold = False
        self.stop_price = entry_price * 0.95

    def update(self, current_price: float) -> str:
        """현재 가격에 따라 HOLD, SELL_HALF 또는 SELL_ALL을 반환한다."""
        if current_price <= 0:
            return "HOLD"

        profit_ratio = (current_price - self.entry_price) / self.entry_price
        if current_price <= self.stop_price and not self.is_half_sold:
            return "SELL_ALL"

        if profit_ratio >= self.take_profit_pct and not self.is_half_sold:
            self.is_half_sold = True
            self.stop_price = self.entry_price
            return "SELL_HALF"

        if self.is_half_sold:
            profit = current_price - self.entry_price
            if profit > 0:
                self.stop_price = max(
                    self.stop_price,
                    self.entry_price + profit * self.trailing_stop_pct,
                )
            if current_price < self.stop_price:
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
