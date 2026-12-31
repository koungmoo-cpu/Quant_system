import numpy as np
import pandas as pd

from services.setup_engine import (
    add_indicators,
    build_backtest_signals,
    detect_bollinger_squeeze,
    detect_power_play,
    detect_pullback,
    detect_vcp,
    evaluate_latest_setup,
    intraday_breakout_state,
)
from services.scanner import is_momentum_growth_stock


def make_ohlcv(close, volume=1_000_000.0):
    close = np.asarray(close, dtype=float)
    if np.isscalar(volume):
        volume = np.full(len(close), float(volume))
    return pd.DataFrame(
        {
            "Open": close * 0.997,
            "High": close * 1.01,
            "Low": close * 0.99,
            "Close": close,
            "Volume": np.asarray(volume, dtype=float),
        },
        index=pd.bdate_range("2024-01-01", periods=len(close)),
    )


def test_ep_requires_ten_percent_gap_and_stays_watch_without_intraday_confirmation():
    df = make_ohlcv(np.linspace(80, 100, 252))
    df.iloc[-1, df.columns.get_loc("Open")] = 111.0
    df.iloc[-1, df.columns.get_loc("High")] = 115.0
    df.iloc[-1, df.columns.get_loc("Low")] = 109.0
    df.iloc[-1, df.columns.get_loc("Close")] = 114.0
    df.iloc[-1, df.columns.get_loc("Volume")] = 4_000_000.0

    result = evaluate_latest_setup(df)

    assert result.strategy == "Qullamaggie - EP"
    assert result.signal == "WATCH"
    assert "장중 Opening Range High 돌파" in result.confirmations_required


def test_nine_percent_gap_is_not_an_ep():
    df = make_ohlcv(np.linspace(80, 100, 252))
    previous_close = df["Close"].iloc[-2]
    df.iloc[-1, df.columns.get_loc("Open")] = previous_close * 1.09
    df.iloc[-1, df.columns.get_loc("High")] = previous_close * 1.13
    df.iloc[-1, df.columns.get_loc("Low")] = previous_close * 1.08
    df.iloc[-1, df.columns.get_loc("Close")] = previous_close * 1.12
    df.iloc[-1, df.columns.get_loc("Volume")] = 4_000_000.0

    assert evaluate_latest_setup(df).strategy != "Qullamaggie - EP"


def test_low_adr_liquid_stock_is_not_removed_before_minervini_analysis():
    df = make_ohlcv(np.linspace(95, 100, 30), volume=2_000_000.0)

    passed, _ = is_momentum_growth_stock(df)

    assert passed is True


def test_qullamaggie_breakout_is_buy_only_after_pivot_break():
    close = np.linspace(60, 100, 252)
    close[-84:-21] = np.linspace(100, 140, 63)
    close[-21:-11] = np.linspace(136, 140, 10)
    close[-11:-1] = np.linspace(138, 140, 10)
    close[-1] = 142.0
    df = make_ohlcv(close)
    # Give the first half of the base a wider range than the second half.
    df.iloc[-21:-11, df.columns.get_loc("Low")] -= 4.0
    df.iloc[-1, df.columns.get_loc("High")] = 143.0

    result = evaluate_latest_setup(df)

    assert result.strategy == "Qullamaggie - Breakout"
    assert result.signal == "BUY"
    assert result.entry_pivot < df["Close"].iloc[-1]


def test_power_play_requires_chronological_double_and_quiet_base():
    close = np.linspace(50, 100, 300)
    close[-61:-21] = np.linspace(60, 125, 40)
    close[-21:-1] = np.linspace(120, 123, 20)
    close[-1] = 127.0
    volume = np.full(300, 1_500_000.0)
    volume[-61:-21] = 2_000_000.0
    volume[-21:-1] = 900_000.0
    volume[-1] = 2_000_000.0
    df = make_ohlcv(close, volume)

    result = detect_power_play(add_indicators(df))

    assert result is not None
    assert result.strategy == "Minervini - Power Play"
    assert result.signal == "BUY"


def test_pullback_is_labeled_as_inspired_and_never_as_confirmed_buy():
    df = make_ohlcv(np.linspace(50, 110, 300))
    sma20 = df["Close"].rolling(20).mean().iloc[-1]
    df.iloc[-1, df.columns.get_loc("Low")] = sma20 * 0.995

    result = detect_pullback(add_indicators(df))

    assert result is not None
    assert result.strategy == "Minervini-inspired Pullback Bounce"
    assert result.signal == "WATCH"


def test_vcp_requires_progressive_contractions_and_volume_dry_up():
    close = np.linspace(50, 100, 252)
    close[-61:-41] = np.linspace(92, 106, 20)
    close[-41:-21] = np.linspace(101, 110, 20)
    close[-21:-1] = np.linspace(108, 114, 20)
    close[-1] = 116.0
    volume = np.full(252, 1_500_000.0)
    volume[-41:-21] = 1_100_000.0
    volume[-21:-1] = 700_000.0
    volume[-1] = 1_600_000.0
    df = make_ohlcv(close, volume)
    df.iloc[-1, df.columns.get_loc("High")] = 117.0

    result = detect_vcp(add_indicators(df))

    assert result is not None
    assert result.strategy == "Minervini - VCP"
    assert result.signal == "BUY"


def test_backtest_ep_is_a_single_day_event_without_three_day_streak():
    df = make_ohlcv(np.linspace(80, 100, 260))
    previous_close = df["Close"].iloc[-2]
    df.iloc[-1, df.columns.get_loc("Open")] = previous_close * 1.11
    df.iloc[-1, df.columns.get_loc("High")] = previous_close * 1.16
    df.iloc[-1, df.columns.get_loc("Low")] = previous_close * 1.10
    df.iloc[-1, df.columns.get_loc("Close")] = previous_close * 1.15
    df.iloc[-1, df.columns.get_loc("Volume")] = 4_000_000.0

    signals = build_backtest_signals(df)

    assert signals["is_ep"].sum() == 1.0
    assert signals["is_ep"].iloc[-1] == 1.0


def test_intraday_signal_moves_both_directions_around_pivot():
    assert intraday_breakout_state(94.99, 100.0) == "WAIT"
    assert intraday_breakout_state(95.0, 100.0) == "WATCH"
    assert intraday_breakout_state(99.99, 100.0) == "WATCH"
    assert intraday_breakout_state(100.0, 100.0) == "BUY"
    assert intraday_breakout_state(99.0, 100.0) == "WATCH"


def test_bollinger_squeeze_breakout_returns_buy_with_volume_and_valid_stop():
    close = np.linspace(50, 100, 260)
    # 60일 중 앞부분에는 적당한 변동성을 두고, 최근 25일은 20일 볼린저밴드가 수축되도록 타이트하게 횡보시킨다.
    close[-75:-26] = 98.0 + 6.0 * np.sin(np.linspace(0, 4 * np.pi, 49))
    close[-26:-1] = np.linspace(100.5, 101.2, 25)
    close[-1] = 104.5
    volume = np.full(260, 1_000_000.0)
    volume[-1] = 1_600_000.0
    df = make_ohlcv(close, volume)
    df.iloc[-1, df.columns.get_loc("Open")] = 101.2
    df.iloc[-1, df.columns.get_loc("High")] = 105.0

    result = detect_bollinger_squeeze(add_indicators(df))

    assert result is not None
    assert result.strategy == "Bollinger Band - Squeeze Breakout"
    assert result.signal == "BUY"
    assert result.stop_loss < result.entry_pivot


def test_pullback_confirmed_with_prior_high_break_and_volume_returns_buy():
    df = make_ohlcv(np.linspace(50, 110, 300), volume=1_000_000.0)
    sma20 = df["Close"].rolling(20).mean().iloc[-2]
    df.iloc[-2, df.columns.get_loc("Low")] = sma20 * 0.995
    prev_high = float(df["High"].iloc[-2])
    df.iloc[-1, df.columns.get_loc("Open")] = prev_high * 0.995
    df.iloc[-1, df.columns.get_loc("Close")] = prev_high * 1.015
    df.iloc[-1, df.columns.get_loc("High")] = prev_high * 1.02
    df.iloc[-1, df.columns.get_loc("Volume")] = 1_500_000.0

    result = detect_pullback(add_indicators(df))

    assert result is not None
    assert result.strategy == "Minervini-inspired Pullback Bounce"
    assert result.signal == "BUY"
    assert result.stop_loss < result.entry_pivot
