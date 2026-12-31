"""Pure OHLCV setup detection shared by the API scanner and backtests.

The detectors intentionally separate a setup that is merely near its pivot
(`WATCH`) from one that has actually broken through it (`BUY`).  They use only
completed daily bars.  Intraday opening-range and news/catalyst confirmation
for an Episodic Pivot must be supplied by a separate real-time data source.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Iterable

import numpy as np
import pandas as pd


MIN_HISTORY = 252


@dataclass(frozen=True)
class SetupResult:
    strategy: str = "No Setup (관망)"
    signal: str = "WAIT"
    entry_pivot: float | None = None
    stop_loss: float | None = None
    details: list[str] = field(default_factory=list)
    confirmations_required: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def _flatten_ohlcv(df: pd.DataFrame) -> pd.DataFrame:
    data = df.copy()
    if isinstance(data.columns, pd.MultiIndex):
        data.columns = data.columns.get_level_values(0)
    required = ["Open", "High", "Low", "Close", "Volume"]
    missing = [column for column in required if column not in data.columns]
    if missing:
        raise ValueError(f"Missing OHLCV columns: {', '.join(missing)}")
    return data[required].dropna().astype(float)


def add_indicators(df: pd.DataFrame) -> pd.DataFrame:
    data = _flatten_ohlcv(df)
    for period in (10, 20, 50, 150, 200):
        data[f"SMA{period}"] = data["Close"].rolling(period).mean()
    data["SMA200_20D_AGO"] = data["SMA200"].shift(20)
    data["AVG_VOL20_PREV"] = data["Volume"].shift(1).rolling(20).mean()
    data["AVG_VOL50_PREV"] = data["Volume"].shift(1).rolling(50).mean()

    previous_close = data["Close"].shift(1)
    true_range = pd.concat(
        [
            data["High"] - data["Low"],
            (data["High"] - previous_close).abs(),
            (data["Low"] - previous_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    data["ATR10"] = true_range.rolling(10).mean()
    data["ADR20"] = ((data["High"] / data["Low"]) - 1).shift(1).rolling(20).mean()

    bb_mid = data["SMA20"]
    bb_std = data["Close"].rolling(20).std(ddof=0)
    data["BB_MID"] = bb_mid
    data["BB_UPPER"] = bb_mid + 2.0 * bb_std
    data["BB_LOWER"] = bb_mid - 2.0 * bb_std
    data["BB_WIDTH"] = (data["BB_UPPER"] - data["BB_LOWER"]) / bb_mid
    data["BB_WIDTH_MEAN60"] = data["BB_WIDTH"].shift(1).rolling(60, min_periods=20).mean()
    return data


def passes_minervini_trend_template(data: pd.DataFrame) -> tuple[bool, list[str]]:
    """Apply the price/MA portion of Minervini's Trend Template.

    Relative-strength rank is deliberately not faked from a single ticker. It
    should be added later using a point-in-time universe and benchmark dataset.
    """
    latest = data.iloc[-1]
    high_52w = float(data["High"].tail(252).max())
    low_52w = float(data["Low"].tail(252).min())
    checks = {
        "주가>50/150/200일선": latest["Close"] > latest["SMA50"] and latest["Close"] > latest["SMA150"] and latest["Close"] > latest["SMA200"],
        "50일선>150일선>200일선": latest["SMA50"] > latest["SMA150"] > latest["SMA200"],
        "200일선 상승": latest["SMA200"] > latest["SMA200_20D_AGO"],
        "52주 저점 대비 +30%": latest["Close"] >= low_52w * 1.30,
        "52주 고점 25% 이내": latest["Close"] >= high_52w * 0.75,
    }
    details = [f"{name}({'O' if passed else 'X'})" for name, passed in checks.items()]
    return all(checks.values()), details


def _range_pct(frame: pd.DataFrame) -> float:
    low = float(frame["Low"].min())
    return (float(frame["High"].max()) - low) / low if low > 0 else np.inf


def _breakout_state(latest: pd.Series, pivot: float, near_pct: float = 0.05) -> str:
    if latest["High"] > pivot and latest["Close"] >= pivot:
        return "BUY"
    if latest["Close"] >= pivot * (1 - near_pct):
        return "WATCH"
    return "WAIT"


def intraday_breakout_state(current_price: float, pivot: float, near_pct: float = 0.05) -> str:
    """Re-evaluate a qualified setup against its pivot using the latest price."""
    if current_price <= 0 or pivot <= 0:
        return "WAIT"
    if current_price >= pivot:
        return "BUY"
    if current_price >= pivot * (1 - near_pct):
        return "WATCH"
    return "WAIT"


def detect_ep(data: pd.DataFrame) -> SetupResult | None:
    latest = data.iloc[-1]
    previous = data.iloc[-2]
    avg_volume = float(latest["AVG_VOL20_PREV"])
    gap = float(latest["Open"] / previous["Close"] - 1)
    volume_ratio = float(latest["Volume"] / avg_volume) if avg_volume > 0 else 0.0
    closes_strong = latest["Close"] > latest["Open"] and latest["Close"] >= previous["High"]
    if gap < 0.10 or volume_ratio < 3.0 or not closes_strong:
        return None

    adr = max(float(latest["ADR20"]), 0.01)
    pivot_ref = float(latest["High"])
    technical_stop = max(float(latest["Low"]), float(latest["Close"] * (1 - 1.5 * adr)))
    if technical_stop >= pivot_ref:
        technical_stop = pivot_ref * (1 - min(1.5 * adr, 0.08))
    return SetupResult(
        strategy="Qullamaggie - EP",
        # Daily bars cannot prove the opening-range entry or the catalyst.
        signal="WATCH",
        entry_pivot=pivot_ref,
        stop_loss=technical_stop,
        details=[f"10%+ 갭(O, {gap:.1%})", f"거래량 3배+(O, {volume_ratio:.1f}x)", "강한 종가(O)"],
        confirmations_required=["실적/뉴스 촉매", "장중 Opening Range High 돌파"],
    )


def detect_power_play(data: pd.DataFrame) -> SetupResult | None:
    # Search for a chronological 100% impulse during the prior eight weeks,
    # followed by at least five completed consolidation bars.
    history = data.iloc[-61:-1]
    latest = data.iloc[-1]
    best: tuple[float, int, int] | None = None
    for low_pos in range(0, len(history) - 6):
        low = float(history["Low"].iloc[low_pos])
        if low <= 0:
            continue
        later = history.iloc[low_pos + 1 :]
        high_pos_rel = int(np.argmax(later["High"].to_numpy()))
        high_pos = low_pos + 1 + high_pos_rel
        base_length = len(history) - high_pos - 1
        rise = float(history["High"].iloc[high_pos]) / low
        if rise >= 2.0 and 5 <= base_length <= 25 and (best is None or rise > best[0]):
            best = (rise, low_pos, high_pos)
    if best is None:
        return None

    rise, _, high_pos = best
    pivot = float(history["High"].iloc[high_pos])
    base = history.iloc[high_pos + 1 :]
    base_low = float(base["Low"].min())
    depth = (pivot - base_low) / pivot
    pre_base_volume = float(history.iloc[: high_pos + 1]["Volume"].tail(20).mean())
    base_volume = float(base["Volume"].mean())
    volume_contracts = pre_base_volume > 0 and base_volume <= pre_base_volume * 0.8
    state = _breakout_state(latest, pivot)
    if depth > 0.25 or not volume_contracts or state == "WAIT":
        return None
    if state == "BUY" and latest["Volume"] < latest["AVG_VOL20_PREV"]:
        state = "WATCH"

    return SetupResult(
        strategy="Minervini - Power Play",
        signal=state,
        entry_pivot=pivot,
        stop_loss=max(base_low, pivot * 0.92),
        details=[f"8주 내 선행상승(O, {rise:.0%})", f"조정폭 25% 이내(O, {depth:.1%})", "베이스 거래량 감소(O)"],
    )


def detect_qullamaggie_breakout(data: pd.DataFrame) -> SetupResult | None:
    latest = data.iloc[-1]
    base = data.iloc[-21:-1]
    impulse = data.iloc[-84:-21]
    if len(impulse) < 40:
        return None

    impulse_low_pos = int(np.argmin(impulse["Low"].to_numpy()))
    later_highs = impulse["High"].iloc[impulse_low_pos:]
    prior_move = float(later_highs.max() / impulse["Low"].iloc[impulse_low_pos] - 1)
    first_half, second_half = base.iloc[:10], base.iloc[10:]
    contraction = _range_pct(second_half) < _range_pct(first_half)
    higher_low = float(second_half["Low"].min()) >= float(first_half["Low"].min())
    rising_mas = latest["SMA10"] > data["SMA10"].iloc[-6] and latest["SMA20"] > data["SMA20"].iloc[-11]
    base_tight = _range_pct(base) <= 0.25
    pivot = float(base["High"].max())
    state = _breakout_state(latest, pivot)
    if prior_move < 0.30 or not (contraction and higher_low and rising_mas and base_tight) or state == "WAIT":
        return None

    adr = max(float(latest["ADR20"]), 0.01)
    stop = max(float(latest["Low"]), pivot * (1 - 1.5 * adr)) if state == "BUY" else float(second_half["Low"].min())
    if stop >= pivot:
        stop = pivot * (1 - min(1.5 * adr, 0.08))
    return SetupResult(
        strategy="Qullamaggie - Breakout",
        signal=state,
        entry_pivot=pivot,
        stop_loss=stop,
        details=[f"선행상승 30%+(O, {prior_move:.1%})", "20일 베이스 수축(O)", "Higher Low(O)", "10/20일선 상승(O)"],
    )


def detect_vcp(data: pd.DataFrame) -> SetupResult | None:
    latest = data.iloc[-1]
    previous = data.iloc[-2]
    gap = float(latest["Open"] / previous["Close"] - 1)
    if gap >= 0.10:
        return None
    trend_ok, trend_details = passes_minervini_trend_template(data)
    if not trend_ok:
        return None

    base = data.iloc[-61:-1]
    oldest, middle, recent = base.iloc[:20], base.iloc[20:40], base.iloc[40:]
    ranges = [_range_pct(chunk) for chunk in (oldest, middle, recent)]
    progressively_tighter = ranges[0] > ranges[1] * 1.05 and ranges[1] > ranges[2] * 1.05 and ranges[2] <= 0.15
    rising_lows = float(oldest["Low"].min()) <= float(middle["Low"].min()) <= float(recent["Low"].min())
    volume_dry = float(recent["Volume"].tail(10).mean()) <= float(base["Volume"].iloc[:50].mean()) * 0.8
    pivot = float(recent["High"].max())
    state = _breakout_state(latest, pivot)
    if not (progressively_tighter and rising_lows and volume_dry) or state == "WAIT":
        return None
    if state == "BUY" and latest["Volume"] < latest["AVG_VOL50_PREV"]:
        state = "WATCH"

    return SetupResult(
        strategy="Minervini - VCP",
        signal=state,
        entry_pivot=pivot,
        stop_loss=max(float(recent["Low"].min()), pivot * 0.92),
        details=trend_details + [f"3단계 수축(O, {ranges[0]:.1%}>{ranges[1]:.1%}>{ranges[2]:.1%})", "Higher Low(O)", "거래량 고갈(O)"],
        confirmations_required=["상대강도(RS) 순위 확인"],
    )


def detect_bollinger_squeeze(data: pd.DataFrame) -> SetupResult | None:
    """상승 추세 내 볼린저밴드 스퀴즈(변동성 수축) 후 상단 밴드 돌파 셋업을 탐지한다."""
    latest = data.iloc[-1]
    previous = data.iloc[-2]
    gap = float(latest["Open"] / previous["Close"] - 1)
    if gap >= 0.10:
        return None
    trend_ok, trend_details = passes_minervini_trend_template(data)
    if not trend_ok:
        return None

    bb_upper = float(latest["BB_UPPER"])
    bb_mid = float(latest["BB_MID"])
    bb_width_mean60 = float(latest["BB_WIDTH_MEAN60"])
    if not np.isfinite(bb_upper) or not np.isfinite(bb_mid) or not np.isfinite(bb_width_mean60) or bb_upper <= 0:
        return None

    recent_widths = data["BB_WIDTH"].iloc[-11:-1].dropna()
    if recent_widths.empty:
        return None
    min_recent_width = float(recent_widths.min())
    is_squeezed = min_recent_width <= 0.15 and min_recent_width <= bb_width_mean60 * 0.85
    if not is_squeezed:
        return None

    avg_vol = float(latest["AVG_VOL20_PREV"])
    vol_ratio = float(latest["Volume"] / avg_vol) if avg_vol > 0 else 0.0
    bullish_breakout = latest["Close"] >= bb_upper and latest["Close"] > latest["Open"]
    near_upper = latest["Close"] >= bb_upper * 0.97

    if bullish_breakout and vol_ratio >= 1.3:
        signal = "BUY"
        band_note = f"상단밴드 돌파(O, 거래량 {vol_ratio:.1f}x)"
        confirmations: list[str] = []
    elif near_upper:
        signal = "WATCH"
        band_note = f"상단밴드 근접/거래량 대기({vol_ratio:.1f}x)"
        confirmations = ["거래량 1.3배 이상 동반 상단밴드 돌파"]
    else:
        return None

    stop = max(bb_mid, bb_upper * 0.95)
    if stop >= bb_upper:
        stop = bb_upper * 0.95

    return SetupResult(
        strategy="Bollinger Band - Squeeze Breakout",
        signal=signal,
        entry_pivot=bb_upper,
        stop_loss=stop,
        details=trend_details + [f"볼린저 스퀴즈(O, 밴드폭 {min_recent_width:.1%})", band_note],
        confirmations_required=confirmations,
    )


def detect_pullback(data: pd.DataFrame) -> SetupResult | None:
    latest = data.iloc[-1]
    previous = data.iloc[-2]
    gap = float(latest["Open"] / previous["Close"] - 1)
    if gap >= 0.10:
        return None
    trend_ok, trend_details = passes_minervini_trend_template(data)
    recent = data.iloc[-5:]
    touched_ma = bool(
        (
            (recent["Low"] <= recent["SMA20"] * 1.01)
            | (recent["Low"] <= recent["SMA50"] * 1.01)
        ).any()
    )
    pulled_back_to_10ma = bool(
        (
            (recent["Low"] <= recent["SMA10"] * 1.01)
            & (recent["Close"] < recent["Open"])
        ).any()
    )
    touched = touched_ma or pulled_back_to_10ma
    bounced = latest["Close"] > latest["Open"] and latest["Close"] > latest["SMA20"] and latest["Close"] > latest["SMA50"]
    if not (trend_ok and touched and bounced):
        return None

    avg_vol = float(latest["AVG_VOL20_PREV"])
    vol_ratio = float(latest["Volume"] / avg_vol) if avg_vol > 0 else 0.0
    prev_high = float(previous["High"])
    confirmed_buy = (
        latest["Close"] > prev_high
        and latest["Close"] > latest["SMA10"]
        and vol_ratio >= 1.2
    )

    entry_pivot = prev_high if confirmed_buy else float(latest["High"])
    stop = float(min(recent["Low"].min(), latest["SMA50"] * 0.98))
    if stop >= entry_pivot:
        stop = entry_pivot * 0.95

    if confirmed_buy:
        return SetupResult(
            strategy="Minervini-inspired Pullback Bounce",
            signal="BUY",
            entry_pivot=entry_pivot,
            stop_loss=stop,
            details=trend_details + ["최근 5일 10/20/50일선 눌림목 지지(O)", f"거래량 동반 양봉 반등 돌파(O, {vol_ratio:.1f}x)"],
        )

    return SetupResult(
        strategy="Minervini-inspired Pullback Bounce",
        signal="WATCH",
        entry_pivot=entry_pivot,
        stop_loss=stop,
        details=trend_details + ["최근 5일 10/20/50일선 테스트(O)", "양봉 반등(O)"],
        confirmations_required=["다음 거래일 반등 고점 돌파"],
    )


DETECTORS: Iterable = (
    detect_ep,
    detect_power_play,
    detect_qullamaggie_breakout,
    detect_vcp,
    detect_bollinger_squeeze,
    detect_pullback,
)


def evaluate_latest_setup(df: pd.DataFrame) -> SetupResult:
    data = add_indicators(df)
    if len(data) < MIN_HISTORY:
        return SetupResult(strategy="Not Enough Data (252d)", details=["최소 252거래일 데이터 필요"])
    # BUY has priority over WATCH; within each state, keep detector order.
    candidates = [result for detector in DETECTORS if (result := detector(data)) is not None]
    for signal in ("BUY", "WATCH"):
        for result in candidates:
            if result.signal == signal:
                return result
    return SetupResult(details=["정교화된 셋업 조건 미달"])


def momentum_score(df: pd.DataFrame) -> int:
    data = _flatten_ohlcv(df)
    if len(data) < 120:
        return 0
    latest = data.iloc[-1]
    high_52w = float(data["High"].tail(252).max())
    momentum_6m = float(latest["Close"] / data["Close"].iloc[-120])
    score = 3 if latest["Close"] >= high_52w * 0.95 else 1 if latest["Close"] >= high_52w * 0.85 else 0
    score += 2 if momentum_6m >= 1.5 else 1 if momentum_6m >= 1.2 else 0
    avg_volume = float(data["Volume"].tail(20).mean())
    score += 3 if latest["Volume"] >= avg_volume * 2 else 1 if latest["Volume"] >= avg_volume * 1.5 else 0
    recent = data.tail(20)
    up_volume = recent.loc[recent["Close"] > recent["Open"], "Volume"].sum()
    down_volume = recent.loc[recent["Close"] < recent["Open"], "Volume"].sum()
    score += 2 if up_volume > down_volume * 1.5 else 1 if up_volume > down_volume else 0
    sma50 = float(data["Close"].rolling(50).mean().iloc[-1])
    gap = float(latest["Close"] / sma50 - 1)
    score += 5 if 0 < gap <= 0.05 else 3 if gap <= 0.15 and gap > 0 else 1 if gap > 0.15 else 0
    tightness = _range_pct(recent.tail(15))
    score += 5 if tightness <= 0.10 else 3 if tightness <= 0.15 else 1 if tightness <= 0.20 else 0
    return min(int(score), 20)


def build_backtest_signals(df: pd.DataFrame) -> pd.DataFrame:
    """Build point-in-time VCP/EP signals without future-bar leakage."""
    raw = _flatten_ohlcv(df)
    data = add_indicators(raw)
    data["is_vcp"] = 0.0
    data["is_ep"] = 0.0
    data["TotalScore"] = 0.0
    for position in range(MIN_HISTORY - 1, len(data)):
        history = data.iloc[: position + 1]
        ep = detect_ep(history)
        vcp = detect_vcp(history)
        # EP is a one-day event in a daily-bar backtest. Catalyst/opening-range
        # confirmation remains an explicit limitation of this approximation.
        data.iloc[position, data.columns.get_loc("is_ep")] = float(ep is not None)
        data.iloc[position, data.columns.get_loc("is_vcp")] = float(vcp is not None and vcp.signal == "BUY")
        data.iloc[position, data.columns.get_loc("TotalScore")] = momentum_score(raw.iloc[: position + 1])
    return data.dropna(subset=["SMA200"])
