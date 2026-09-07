"""
=============================================================================
 Signal-Age Entry Strategy — Backtrader 백테스트
=============================================================================
 전략 개요:
   - 커스텀 Score(0~20점) 인디케이터를 매 봉마다 산출
   - Score 5~10점 구간을 3일 연속 유지(Signal Age ≥ 3)한 다음 날 시가 매수
   - 매수 후 10영업일 경과 시 시가 청산  (Time-based Exit)
   - Score가 0점으로 떨어지면 즉시 다음 날 시가 손절 (Score-based Stop)
   - 포트폴리오 자산의 20% 비중 진입 / 수수료 0.1%

 실행:
   python -m backend.backtests.signal_age

 출력:
   - 콘솔: 최종 자본금 / 총 수익률 / MDD / Sharpe Ratio / 거래 내역
   - 차트: Candlestick + 매수·매도 타점  (cerebro.plot)

 주의:
   - 차트 렌더링은 Desktop GUI 환경(TkAgg)에서 동작합니다.
   - headless 서버에서는 하단 matplotlib.use("Agg")를 활성화하고
     cerebro.plot() 블록을 fig.savefig("bt.png")로 교체하세요.
=============================================================================
"""

import sys
import warnings
from datetime import datetime
from pathlib import Path

import backtrader as bt
import backtrader.analyzers as btanalyzers
import numpy as np
import pandas as pd
import yfinance as yf

warnings.filterwarnings("ignore")

# ─────────────────────────────────────────────────────────────────────────────
# 0. 전략 설정 상수
# ─────────────────────────────────────────────────────────────────────────────
TICKERS     = ["AAPL", "MSFT", "GOOGL", "AMZN", "NVDA"]
BENCHMARK   = "SPY"
START       = "2025-01-01"
END         = "2025-12-31"
INIT_CASH   = 100_000.0
COMMISSION  = 0.001           # 0.1% (슬리피지 포함)

SCORE_LOW   = 5               # 진입 Score 하한 (이상)
SCORE_HIGH  = 10              # 진입 Score 상한 (이하)
SIGNAL_DAYS = 3               # 연속 유지 최소 일수
HOLD_DAYS   = 10              # 보유 기간 (영업일)
SCORE_EXIT  = 0               # 손절 트리거 Score
ALLOC_PCT   = 0.20            # 종목당 자산 비중

SEP  = "=" * 64
SEP2 = "-" * 64
OUTPUT_DIR = Path(__file__).resolve().parent / "output"


# ─────────────────────────────────────────────────────────────────────────────
# 1. 데이터 다운로드 헬퍼
# ─────────────────────────────────────────────────────────────────────────────
def download_to_feed(ticker: str, start: str, end: str):
    """yfinance → Backtrader PandasData 피드 변환."""
    df = yf.download(ticker, start=start, end=end, progress=False, auto_adjust=True)
    if df.empty:
        print(f"  [WARN] {ticker} 데이터 없음 — 스킵")
        return None
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    df = df[["Open", "High", "Low", "Close", "Volume"]].dropna()
    df.index = pd.to_datetime(df.index)
    feed = bt.feeds.PandasData(
        dataname=df,
        fromdate=datetime.strptime(start, "%Y-%m-%d"),
        todate=datetime.strptime(end, "%Y-%m-%d"),
    )
    feed._name = ticker
    return feed


# ─────────────────────────────────────────────────────────────────────────────
# 2. 커스텀 Score 인디케이터
#    ※ Python 3.12+ / Backtrader 1.9.78 호환:
#       __init__ 에서 라인 간 비교 연산자(>, <) 사용 금지
#       → next() 에서 순수 float() 비교만 사용
# ─────────────────────────────────────────────────────────────────────────────
class MomentumScore(bt.Indicator):
    """
    0~20점 모멘텀 스코어 인디케이터.

    배점 기준:
      [+5] 종가 > SMA(20)
      [+4] 종가 > SMA(50)
      [+4] RSI(14) > 50
      [+3] Bollinger %B > 0.8
      [+4] (종가 - SMA20) / ATR(14) > 1.0  ← MA20-ATR 확장도
    """

    lines  = ("score",)
    params = (
        ("sma_fast",   20),
        ("sma_slow",   50),
        ("rsi_period", 14),
        ("bb_period",  20),
        ("bb_dev",      2.0),
        ("atr_period", 14),
    )
    plotinfo  = dict(subplot=True, plotname="Momentum Score (0~20pt)")
    plotlines = dict(score=dict(color="navy", linewidth=1.2))

    def __init__(self):
        # 사전 계산 인디케이터 — 비교 연산자 없이 원시 저장만
        self.sma20 = bt.ind.SMA(self.data.close, period=self.p.sma_fast)
        self.sma50 = bt.ind.SMA(self.data.close, period=self.p.sma_slow)
        self.rsi   = bt.ind.RSI(
            self.data.close,
            period=self.p.rsi_period,
            safediv=True,
        )
        self.bb  = bt.ind.BollingerBands(
            self.data.close,
            period=self.p.bb_period,
            devfactor=self.p.bb_dev,
        )
        self.atr = bt.ind.ATR(self.data, period=self.p.atr_period)
        # warmup: max(sma_slow=50, rsi=14, bb=20, atr=14) = 50
        self.addminperiod(self.p.sma_slow)

    def next(self):
        """매 봉마다 순수 float 비교로 Score 산출."""
        c      = float(self.data.close[0])
        sma20  = float(self.sma20[0])
        sma50  = float(self.sma50[0])
        rsi    = float(self.rsi[0])
        bb_top = float(self.bb.lines.top[0])
        bb_bot = float(self.bb.lines.bot[0])
        atr    = float(self.atr[0])

        score = 0

        if c > sma20:                          # [+5] 종가 > SMA20
            score += 5
        if c > sma50:                          # [+4] 종가 > SMA50
            score += 4
        if rsi > 50:                           # [+4] RSI > 50
            score += 4

        bb_range = bb_top - bb_bot             # [+3] Bollinger %B > 0.8
        if bb_range > 0 and (c - bb_bot) / bb_range > 0.8:
            score += 3

        if atr > 0 and (c - sma20) / atr > 1.0:  # [+4] MA20-ATR 확장도 > 1
            score += 4

        self.lines.score[0] = float(score)


# ─────────────────────────────────────────────────────────────────────────────
# 3. 전략 클래스
# ─────────────────────────────────────────────────────────────────────────────
class SignalAgeStrategy(bt.Strategy):
    """
    Signal-Age 기반 진입 리스크 제어 전략.
    (수익률 +15% 도달 시 50% 1차 익절, 남은 물량은 고점 대비 7% 하락 시 트레일링 스탑 적용)
    """

    params = (
        ("score_low",   SCORE_LOW),
        ("score_high",  SCORE_HIGH),
        ("signal_days", SIGNAL_DAYS),
        ("score_exit",  SCORE_EXIT),
        ("alloc_pct",   ALLOC_PCT),
        ("verbose",     True),
        ("tp_pct",      0.15),  # 15% 1차 익절
        ("trail_pct",   0.07),  # 7% 트레일링 스탑
    )

    def __init__(self):
        self.scores       = {}
        self.signal_age   = {}
        self.entry_bar    = {}
        self.pending_buy  = {}
        self.pending_sell = {}

        self.pending_tp1  = {}
        self.tp1_hit      = {}
        self.entry_price  = {}
        self.max_price    = {}

        self.trade_log    = []
        self.bar_count    = 0

        for data in self.datas:
            name = data._name
            if name == BENCHMARK:
                continue
            self.scores[name]       = MomentumScore(data)
            self.signal_age[name]   = 0
            self.entry_bar[name]    = None
            self.pending_buy[name]  = False
            self.pending_sell[name] = None

            self.pending_tp1[name]  = False
            self.tp1_hit[name]      = False
            self.entry_price[name]  = 0.0
            self.max_price[name]    = 0.0

    def next(self):
        self.bar_count += 1

        for data in self.datas:
            name = data._name
            if name == BENCHMARK or name not in self.scores:
                continue

            # ── Score 값 추출 (NaN 방어) ──────────────────────────────────
            si = self.scores[name]
            if len(si.lines.score) < 1:
                continue
            score = float(si.lines.score[0])
            if score != score:   # NaN check (IEEE 754)
                continue

            pos = self.getposition(data)

            # ── 1. 매수 예약 처리 ─────────────────────────────────────────
            if self.pending_buy[name]:
                self.pending_buy[name] = False
                open_price = float(data.open[0])
                target_val = self.broker.getvalue() * self.p.alloc_pct
                size       = int(target_val / open_price)
                cash       = self.broker.getcash()
                if size > 0 and cash >= size * open_price * (1 + COMMISSION):
                    self.buy(data=data, size=size, exectype=bt.Order.Market)
                    self.entry_bar[name]   = self.bar_count
                    self.entry_price[name] = open_price
                    self.max_price[name]   = open_price
                    self.tp1_hit[name]     = False
                    if self.p.verbose:
                        print(
                            f"  [BUY ] {name:5s} | "
                            f"{bt.num2date(data.datetime[0]).date()} | "
                            f"@Open={open_price:>8.2f} | "
                            f"Size={size:>5} | Score={score:.0f}"
                        )
                continue

            # ── 2. 매도 예약 처리 (전량 및 부분 익절) ────────────────────────
            if self.pending_sell[name] and pos.size > 0:
                reason = self.pending_sell[name]
                self.pending_sell[name] = None
                self.pending_tp1[name] = False  # 전량 매도 시 부분 익절 플래그 초기화
                self.sell(data=data, size=pos.size, exectype=bt.Order.Market)
                if self.p.verbose:
                    print(
                        f"  [SELL] {name:5s} | "
                        f"{bt.num2date(data.datetime[0]).date()} | "
                        f"@Open={float(data.open[0]):>8.2f} | "
                        f"Reason={reason:<12} | Score={score:.0f}"
                    )
                continue

            if self.pending_tp1[name] and pos.size > 0:
                self.pending_tp1[name] = False
                sell_size = pos.size // 2
                if sell_size > 0:
                    self.sell(data=data, size=sell_size, exectype=bt.Order.Market)
                    self.tp1_hit[name] = True
                    if self.p.verbose:
                        print(
                            f"  [TP_1] {name:5s} | "
                            f"{bt.num2date(data.datetime[0]).date()} | "
                            f"@Open={float(data.open[0]):>8.2f} | "
                            f"Size={sell_size:>5} (50% 부분 익절)"
                        )

            # ── 3. 포지션 없음 → Signal Age 관리 & 진입 예약 ──────────────
            if pos.size == 0:
                if self.p.score_low <= score <= self.p.score_high:
                    self.signal_age[name] += 1
                else:
                    self.signal_age[name] = 0

                if self.signal_age[name] >= self.p.signal_days:
                    self.pending_buy[name]  = True
                    self.signal_age[name]   = 0   # 진입 예약 후 카운터 리셋

            # ── 4. 포지션 있음 → 손절/익절/트레일링스탑 조건 확인 ──────────
            else:
                c = float(data.close[0])
                h = float(data.high[0])

                # 최고가 갱신
                self.max_price[name] = max(self.max_price[name], h)

                # 4-1. Score 손절 (우선순위 1)
                if score <= self.p.score_exit:
                    self.pending_sell[name] = "score_stop"
                # 4-2. 1차 익절 조건 (+15% 도달 시)
                elif not self.tp1_hit[name] and not self.pending_tp1[name] and c >= self.entry_price[name] * (1 + self.p.tp_pct):
                    self.pending_tp1[name] = True
                # 4-3. 트레일링 스탑 (고점 대비 7% 하락 시)
                elif c <= self.max_price[name] * (1 - self.p.trail_pct):
                    self.pending_sell[name] = "trail_stop"

    def notify_trade(self, trade):
        if trade.isclosed:
            self.trade_log.append({
                "ticker":  trade.data._name,
                "pnl":     round(trade.pnl, 2),
                "pnlcomm": round(trade.pnlcomm, 2),
            })

    def notify_order(self, order):
        if order.status in [order.Margin, order.Rejected]:
            print(
                f"  [ORDER_FAIL] {order.data._name} | "
                f"Status={order.getstatusname()}"
            )

    def stop(self):
        """백테스트 종료 후 거래 내역 요약 출력."""
        if not self.trade_log:
            print("  [INFO] 체결된 거래가 없습니다.")
            return

        df    = pd.DataFrame(self.trade_log)
        wins  = df[df["pnlcomm"] > 0]
        loses = df[df["pnlcomm"] <= 0]

        print("\n" + SEP2)
        print("  거래 내역 요약")
        print(SEP2)
        print(f"  {'총 거래 수':<22}: {len(df)}건")
        print(f"  {'승리 거래':<22}: {len(wins)}건  "
              f"(승률 {len(wins)/len(df)*100:.1f}%)")
        print(f"  {'패배 거래':<22}: {len(loses)}건")
        print(f"  {'평균 손익 (수수료 포함)':<22}: ${df['pnlcomm'].mean():.2f}")
        print(f"  {'총 손익 합계':<22}: ${df['pnlcomm'].sum():,.2f}")
        print("\n  [종목별 손익 집계]")
        by_ticker = (
            df.groupby("ticker")["pnlcomm"]
            .agg(["count", "sum", "mean"])
            .rename(columns={
                "count": "거래수",
                "sum":   "총손익($)",
                "mean":  "평균손익($)",
            })
        )
        print(by_ticker.to_string())


# ─────────────────────────────────────────────────────────────────────────────
# 4. 분석 헬퍼 함수
# ─────────────────────────────────────────────────────────────────────────────
def calc_mdd(value_series: list) -> float:
    """포트폴리오 가치 시계열에서 최대 낙폭(MDD, %)을 계산한다."""
    arr      = np.array(value_series, dtype=float)
    peak     = np.maximum.accumulate(arr)
    drawdown = (arr - peak) / (peak + 1e-10)
    return float(drawdown.min()) * 100


def calc_spy_bh_return(start: str, end: str) -> float:
    """SPY 단순 Buy & Hold 수익률(%)을 계산한다."""
    spy = yf.download(BENCHMARK, start=start, end=end, progress=False, auto_adjust=True)
    if spy.empty:
        return 0.0
    if isinstance(spy.columns, pd.MultiIndex):
        spy.columns = spy.columns.get_level_values(0)
    first = float(spy["Close"].iloc[0])
    last  = float(spy["Close"].iloc[-1])
    return (last - first) / first * 100


# ─────────────────────────────────────────────────────────────────────────────
# 5. 최종 리포트 출력
# ─────────────────────────────────────────────────────────────────────────────
def print_results(
    final_val:    float,
    init_cash:    float,
    sharpe_ratio,
    mdd:          float,
    spy_return:   float,
) -> None:
    total_return = (final_val - init_cash) / init_cash * 100
    sharpe_str   = f"{sharpe_ratio:.4f}" if sharpe_ratio is not None else "N/A"

    print()
    print(SEP)
    print("  백테스트 최종 결과 리포트")
    print(SEP)
    print(f"  {'기간':<26}: {START}  ~  {END}")
    print(f"  {'유니버스':<26}: {', '.join(TICKERS)}")
    print(f"  {'초기 자본금':<26}: ${init_cash:>12,.0f}")
    print(f"  {'최종 자본금':<26}: ${final_val:>12,.2f}")
    print(SEP2)
    print(f"  {'총 누적 수익률':<26}: {total_return:>+.2f}%")
    print(f"  {'SPY B&H 수익률 (벤치마크)':<26}: {spy_return:>+.2f}%")
    print(f"  {'초과 수익 (Alpha)':<26}: {total_return - spy_return:>+.2f}%")
    print(SEP2)
    print(f"  {'최대 낙폭 (MDD)':<26}: {mdd:.2f}%")
    print(f"  {'샤프 지수 (Sharpe Ratio)':<26}: {sharpe_str}")
    print(SEP)
    print("\n  [전략 파라미터]")
    print(f"    Score 진입 구간  : {SCORE_LOW} ~ {SCORE_HIGH}점")
    print(f"    Signal Age 조건  : {SIGNAL_DAYS}일 연속 유지 후 진입")
    print(f"    1차 익절 조건    : 수익률 +15% 도달 시 보유 물량 50% 매도")
    print(f"    트레일링 스탑    : 진입 후 고점 대비 7% 하락 시 전량 매도")
    print(f"    Score 손절 기준  : Score ≤ {SCORE_EXIT}점 (Score-based Stop)")
    print(f"    종목당 비중      : {ALLOC_PCT * 100:.0f}%")
    print(f"    수수료           : {COMMISSION * 100:.1f}%")
    print(SEP)


# ─────────────────────────────────────────────────────────────────────────────
# 6. 메인
# ─────────────────────────────────────────────────────────────────────────────
def main():
    import os
    import matplotlib

    # MPLBACKEND=Agg 또는 --no-plot 인자로 headless 모드 자동 전환
    no_plot     = "--no-plot" in sys.argv or os.environ.get("BACKTEST_NOPLOT", "") == "1"
    mpl_backend = os.environ.get("MPLBACKEND", "")
    headless    = no_plot or mpl_backend.lower() == "agg"

    if headless:
        matplotlib.use("Agg")
    else:
        try:
            matplotlib.use("TkAgg")   # macOS GUI
        except Exception:
            matplotlib.use("Agg")
            headless = True

    print(SEP)
    print("  Signal-Age Entry Strategy — Backtrader 백테스트 시작")
    print(SEP)

    # ─ Cerebro 초기화 ─────────────────────────────────────────────────────
    cerebro = bt.Cerebro(stdstats=True)
    cerebro.broker.setcash(INIT_CASH)
    cerebro.broker.setcommission(commission=COMMISSION)

    # ─ 데이터 피드 로딩 ───────────────────────────────────────────────────
    print("\n[STEP 1] 데이터 다운로드 중...")
    loaded = []
    for ticker in TICKERS:
        feed = download_to_feed(ticker, START, END)
        if feed is not None:
            cerebro.adddata(feed, name=ticker)
            loaded.append(ticker)
            print(f"  ✅ {ticker} 로드 완료")

    # SPY 벤치마크 피드 (차트 표시용, 거래 신호 미사용)
    spy_feed = download_to_feed(BENCHMARK, START, END)
    if spy_feed is not None:
        cerebro.adddata(spy_feed, name=BENCHMARK)
        print(f"  ✅ {BENCHMARK} (벤치마크) 로드 완료")

    if not loaded:
        print("[ERROR] 로드된 데이터가 없습니다. 네트워크를 확인하세요.")
        sys.exit(1)

    # ─ 전략 & 분석기 ──────────────────────────────────────────────────────
    cerebro.addstrategy(SignalAgeStrategy)

    cerebro.addanalyzer(
        btanalyzers.SharpeRatio,
        _name="sharpe",
        riskfreerate=0.04,      # 무위험 이자율 4%
        annualize=True,
        timeframe=bt.TimeFrame.Days,
    )
    cerebro.addanalyzer(
        btanalyzers.TimeReturn,
        _name="time_return",
        timeframe=bt.TimeFrame.Days,
    )
    cerebro.addanalyzer(btanalyzers.TradeAnalyzer, _name="trades")

    # ─ 실행 ───────────────────────────────────────────────────────────────
    print("\n[STEP 2] 백테스트 실행 중...\n")
    results = cerebro.run()
    strat   = results[0]

    # ─ 지표 계산 ──────────────────────────────────────────────────────────
    print("\n[STEP 3] 성과 지표 계산 중...")

    final_val    = cerebro.broker.getvalue()
    sharpe_dict  = strat.analyzers.sharpe.get_analysis()
    sharpe_ratio = sharpe_dict.get("sharperatio", None)

    time_return  = strat.analyzers.time_return.get_analysis()
    cum_values   = [INIT_CASH]
    for r in time_return.values():
        cum_values.append(cum_values[-1] * (1 + r))
    mdd        = calc_mdd(cum_values)
    spy_return = calc_spy_bh_return(START, END)

    # ─ 결과 출력 ─────────────────────────────────────────────────────────
    print_results(final_val, INIT_CASH, sharpe_ratio, mdd, spy_return)

    # ─ 차트 렌더링 ───────────────────────────────────────────────────────
    if headless:
        print("\n[STEP 4] 차트 PNG 저장 중 (headless 모드)...")
        try:
            figs = cerebro.plot(
                style="candlestick",
                barup="green",
                bardown="red",
                volup="lightgreen",
                voldown="lightcoral",
                fmt_x_ticks="%Y-%m",
                grid=True,
                iplot=False,
            )
            if figs and figs[0]:
                OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
                out_png = OUTPUT_DIR / "signal_age_chart.png"
                figs[0][0].savefig(out_png, dpi=120, bbox_inches="tight")
                print(f"  ✅ 차트 저장 완료 → {out_png}")
        except Exception as e:
            print(f"  [WARN] 차트 저장 실패: {e}")
    else:
        print("\n[STEP 4] 차트 렌더링 중...")
        print("  매수(▲) / 매도(▼) 타점이 캔들차트에 표시됩니다.")
        print("  (창을 닫으면 종료)\n")
        try:
            cerebro.plot(
                style="candlestick",
                barup="green",
                bardown="red",
                volup="lightgreen",
                voldown="lightcoral",
                fmt_x_ticks="%Y-%m",
                grid=True,
                iplot=False,
            )
        except Exception as e:
            print(f"  [WARN] 차트 렌더링 실패: {e}")
            print("  headless 환경이면 MPLBACKEND=Agg 또는 --no-plot 인자를 사용하세요.")


if __name__ == "__main__":
    main()
