"""VCP/EP 패턴과 모멘텀 점수를 결합한 독립 백테스트."""

import warnings
from datetime import datetime
from pathlib import Path
import sys

import backtrader as bt
import backtrader.analyzers as btanalyzers
import numpy as np
import pandas as pd
import yfinance as yf

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from services.setup_engine import build_backtest_signals

warnings.filterwarnings("ignore")

# ─────────────────────────────────────────────────────────────────────────────
# 0. 전략 설정 상수
# ─────────────────────────────────────────────────────────────────────────────
START       = "2017-01-01"  # 200일선 지표 계산용 여유 기간 확보
END         = "2025-12-31"  # 2025년 말까지
TEST_START  = "2019-01-01"  # 실제 백테스트 진입 시작일

INIT_CASH   = 1_000_000.0     # 자금 제한을 없애기 위해 넉넉히 100만 달러 설정
FIXED_TRADE = 10_000.0        # 매 거래마다 10,000달러 고정 투자
COMMISSION  = 0.001           # 0.1% 수수료

TP_PCT      = 0.15            # 1차 익절 +15%
TRAIL_PCT   = 0.07            # 고점 대비 트레일링 스탑 -7%
SCORE_EXIT  = 0               # 스코어 기반 손절 (0점 이하)

# 대표 50개 관심종목 (나스닥/S&P 주도주 위주)
TICKERS = [
    "AAPL", "MSFT", "NVDA", "GOOGL", "AMZN", "META", "TSLA", "AVGO", "COST", "NFLX",
    "AMD", "CRM", "INTC", "CSCO", "QCOM", "TXN", "AMAT", "INTU",
    "IBM", "NOW", "AMGN", "ISRG", "SYK", "V", "MA", "JPM", "BAC", "WFC",
    "UNH", "JNJ", "LLY", "PG", "HD", "CVX", "XOM", "ABBV", "MRK", "PEP",
    "KO", "WMT", "MCD", "TMO", "DIS", "ADBE", "NKE", "PFE", "VZ", "CMCSA"
]
BENCHMARK = "SPY"
BENCHMARK2 = "QQQ"

# ─────────────────────────────────────────────────────────────────────────────
# 1. 커스텀 데이터 피드 (Pandas 연동)
# ─────────────────────────────────────────────────────────────────────────────
class PatternData(bt.feeds.PandasData):
    """Pandas에서 사전 계산된 패턴/스코어 컬럼을 Backtrader로 전달하기 위한 커스텀 피드"""
    lines = ('is_vcp', 'is_ep', 'score',)
    params = (
        ('is_vcp', 'is_vcp'),
        ('is_ep', 'is_ep'),
        ('score', 'TotalScore'),
    )

# ─────────────────────────────────────────────────────────────────────────────
# 2. Pandas 사전 계산 로직 (VCP, EP, Score)
# ─────────────────────────────────────────────────────────────────────────────
def prepare_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    """실전 스캐너와 동일한 공통 엔진으로 point-in-time 신호를 계산한다."""
    return build_backtest_signals(df)

# ─────────────────────────────────────────────────────────────────────────────
# 3. 전략 클래스
# ─────────────────────────────────────────────────────────────────────────────
class AdvancedPatternStrategy(bt.Strategy):
    params = (
        ("tp_pct", TP_PCT),
        ("trail_pct", TRAIL_PCT),
        ("score_exit", SCORE_EXIT),
        ("test_start", TEST_START),
    )

    def __init__(self):
        self.entry_price  = {}
        self.max_price    = {}
        self.tp1_hit      = {}
        self.pending_tp1  = {}
        self.pending_sell = {}
        self.pending_buy  = {}
        self.entry_score  = {}

        self.trade_log    = []

        # Test start date parsing
        self.start_dt = datetime.strptime(self.p.test_start, "%Y-%m-%d").date()

        self.spy_data = None
        self.qqq_data = None

        for data in self.datas:
            name = data._name
            if name == BENCHMARK:
                self.spy_data = data
                self.spy_sma10 = bt.indicators.SMA(data.close, period=10)
            elif name == BENCHMARK2:
                self.qqq_data = data
                self.qqq_sma10 = bt.indicators.SMA(data.close, period=10)
            else:
                self.entry_price[name]  = 0.0
                self.max_price[name]    = 0.0
                self.tp1_hit[name]      = False
                self.pending_tp1[name]  = False
                self.pending_sell[name] = None
                self.pending_buy[name]  = False
                self.entry_score[name]  = 0

        self.max_invested = 0.0

    def next(self):
        current_date = self.datas[0].datetime.date(0)

        # 실제 테스트 시작일 이전 데이터는 지표 계산용 웜업으로만 사용
        if current_date < self.start_dt:
            return

        # --- Market Filter (SPY > 10 SMA) ---
        market_bullish = False
        if self.spy_data:
            if len(self.spy_data) >= 10:
                if self.spy_data.close[0] > self.spy_sma10[0]:
                    market_bullish = True

        for data in self.datas:
            name = data._name
            if name in [BENCHMARK, BENCHMARK2]:
                continue

            if len(data) < 1:
                continue

            pos = self.getposition(data)
            c = float(data.close[0])
            score = float(data.score[0])

            # ── 1. 이미 제출된 매수 주문 처리 대기 ─────────
            if self.pending_buy[name]:
                continue

            # ── 2. 예약 매도 처리 ──────────────────────────
            if self.pending_sell[name] and pos.size > 0:
                reason = self.pending_sell[name]
                self.pending_sell[name] = None
                self.pending_tp1[name] = False
                self.sell(data=data, size=pos.size, exectype=bt.Order.Market)
                continue

            if self.pending_tp1[name] and pos.size > 0:
                self.pending_tp1[name] = False
                sell_size = pos.size // 2
                if sell_size > 0:
                    self.sell(data=data, size=sell_size, exectype=bt.Order.Market)
                    self.tp1_hit[name] = True

            # ── 3. 신규 진입 조건 (포지션 없음) ──────────
            if pos.size == 0:
                # 2022년은 매매에서 원천 배제 (요구사항)
                if current_date.year == 2022:
                    continue

                is_vcp = data.is_vcp[0] == 1.0
                is_ep  = data.is_ep[0] == 1.0

                # EP는 당일 이벤트이므로 즉시 처리한다. VCP에만 시장 추세
                # 필터를 적용하고, 더 이상 서로 다른 셋업을 3일 누적하지 않는다.
                if is_ep or (market_bullish and is_vcp):
                    size = int(FIXED_TRADE / c)
                    cash = self.broker.getcash()
                    if size > 0 and cash >= size * c * (1 + COMMISSION):
                        # 현재 bar에서 주문을 제출하면 Backtrader가 다음 bar
                        # 시가에 체결한다. 별도 예약 단계를 두면 하루 더 늦어진다.
                        self.buy(data=data, size=size, exectype=bt.Order.Market)
                        self.pending_buy[name] = True
                        self.entry_score[name] = score

            # ── 4. 청산 조건 확인 (포지션 있음) ──────────
            else:
                h = float(data.high[0])
                self.max_price[name] = max(self.max_price[name], h)

                # 4-1. Score 손절
                if score <= self.p.score_exit:
                    self.pending_sell[name] = "score_stop"
                # 4-2. 1차 익절 (15%)
                elif not self.tp1_hit[name] and not self.pending_tp1[name] and c >= self.entry_price[name] * (1 + self.p.tp_pct):
                    self.pending_tp1[name] = True
                # 4-3. 트레일링 스탑 (-7%)
                elif c <= self.max_price[name] * (1 - self.p.trail_pct):
                    self.pending_sell[name] = "trail_stop"

        # 이번 턴의 총 투자금(모든 포지션의 현재가치 합산) 계산
        current_invested = 0.0
        for data in self.datas:
            if data._name in [BENCHMARK, BENCHMARK2]: continue
            pos = self.getposition(data)
            if pos.size > 0:
                current_invested += pos.size * float(data.close[0])

        if current_invested > self.max_invested:
            self.max_invested = current_invested

    def notify_trade(self, trade):
        if trade.isclosed:
            self.trade_log.append({
                "ticker":      trade.data._name,
                "pnl":         round(trade.pnl, 2),
                "pnlcomm":     round(trade.pnlcomm, 2),
                "entry_score": self.entry_score.get(trade.data._name, 0),
                "close_year":  self.datas[0].datetime.date(0).year
            })

    def notify_order(self, order):
        if order.status in (order.Submitted, order.Accepted):
            return
        name = order.data._name
        if order.isbuy():
            self.pending_buy[name] = False
            if order.status == order.Completed:
                self.entry_price[name] = float(order.executed.price)
                self.max_price[name] = float(order.executed.price)
                self.tp1_hit[name] = False


# ─────────────────────────────────────────────────────────────────────────────
# 4. 실행 메인 함수
# ─────────────────────────────────────────────────────────────────────────────
def main():
    print("="*70)
    print(" 🚀 Advanced Pattern Backtest (VCP & EP + 5~20점 스코어 + TS)")
    print("="*70)

    # 1. 데이터 다운로드
    all_tickers = TICKERS + [BENCHMARK, BENCHMARK2]
    print(f"  [STEP 1] 데이터 다운로드 중... ({len(all_tickers)}종목)")
    raw_data = yf.download(
        all_tickers,
        start=START,
        end=END,
        group_by="ticker",
        progress=False,
        threads=True,
    )
    if raw_data.empty:
        raise RuntimeError("가격 데이터를 내려받지 못했습니다.")

    cerebro = bt.Cerebro()
    cerebro.broker.setcash(INIT_CASH)
    cerebro.broker.setcommission(commission=COMMISSION)

    # 2. 데이터 피드 주입
    print("  [STEP 2] 패턴/스코어 계산 및 엔진 주입...")
    loaded = []
    for ticker in all_tickers:
        try:
            df = raw_data[ticker].dropna() if len(all_tickers) > 1 else raw_data.dropna()
            if df.empty: continue

            if ticker in [BENCHMARK, BENCHMARK2]:
                # 벤치마크는 더미값으로 채움
                df = df.copy()
                df['is_vcp'] = 0.0
                df['is_ep'] = 0.0
                df['TotalScore'] = 0.0
            else:
                df = prepare_dataframe(df)

            if df.empty: continue

            # Backtrader 동기화 문제 해결: 2019년 이전 데이터가 없는 신규 상장주(PLTR, UBER 등) 제외
            first_date = df.index[0]
            if first_date > pd.to_datetime("2018-06-01"):
                print(f"    - {ticker} 제외: 데이터 시작일이 너무 늦습니다 ({first_date.date()})")
                continue

            feed = PatternData(dataname=df)
            feed._name = ticker
            cerebro.adddata(feed)
            loaded.append(ticker)
        except Exception as e:
            print(f"    - {ticker} 처리 에러: {e}")
            continue

    if BENCHMARK not in loaded:
        raise RuntimeError(f"필수 벤치마크 {BENCHMARK} 데이터를 로드하지 못했습니다.")
    if not any(ticker not in (BENCHMARK, BENCHMARK2) for ticker in loaded):
        raise RuntimeError("백테스트할 종목 데이터를 로드하지 못했습니다.")

    cerebro.addstrategy(AdvancedPatternStrategy)
    cerebro.addanalyzer(btanalyzers.SharpeRatio, riskfreerate=0.04, annualize=True, timeframe=bt.TimeFrame.Days)
    cerebro.addanalyzer(btanalyzers.TimeReturn, timeframe=bt.TimeFrame.Days, _name="timereturn")

    print(f"\n  [STEP 3] 백테스트 실행 (대상 기간: {TEST_START} ~ {END})\n")
    results = cerebro.run()
    strat = results[0]

    # --- 결과 출력 ---
    final_val = cerebro.broker.getvalue()
    total_ret = (final_val - INIT_CASH) / INIT_CASH * 100

    # MDD 계산
    tr = strat.analyzers.timereturn.get_analysis()
    if tr:
        df_ret = pd.Series(tr)
        df_ret = df_ret[df_ret.index >= pd.to_datetime(TEST_START)]
        if df_ret.empty:
            mdd = 0.0
        else:
            cum = (1 + df_ret).cumprod()
            mdd = (cum / cum.cummax() - 1).min() * 100
    else:
        mdd = 0.0

    sharpe = strat.analyzers.sharperatio.get_analysis().get("sharperatio", None)

    print("="*70)
    print("  백테스트 최종 결과 리포트")
    print("="*70)
    print(f"  초기 자본금 : ${INIT_CASH:>12,.0f}")
    print(f"  최종 자본금 : ${final_val:>12,.2f}")
    print(f"  최대 투입금 : ${strat.max_invested:>12,.2f} (동시 운용 최대 자금)")
    print(f"  총 수익률   : {total_ret:>+.2f}%")
    print(f"  최대 낙폭   : {mdd:.2f}%")
    print(f"  샤프 지수   : {sharpe if sharpe else 'N/A'}")
    print("="*70)

    trade_log = strat.trade_log
    if trade_log:
        df_trades = pd.DataFrame(trade_log)

        # 2022년도 데이터 제외 (요구사항)
        df_trades = df_trades[df_trades['close_year'] != 2022]

        if df_trades.empty:
            print("\n  [INFO] 2022년 제외 후 집계할 거래가 없습니다.")
            return

        wins = df_trades[df_trades['pnlcomm'] > 0]
        print(f"\n  [거래 요약 (2022년 제외)]")
        print(f"  총 거래수 : {len(df_trades)}건")
        print(f"  승 률     : {len(wins)/len(df_trades)*100:.1f}%")
        print(f"  총 손익   : ${df_trades['pnlcomm'].sum():,.2f}")

        print("\n  [진입 스코어(Score)별 성과 분석]")
        # 그룹화 (2~4점, 5~9점, 10~14점, 15~20점)
        bins = [1, 4, 9, 14, 20]
        labels = ['2~4점', '5~9점', '10~14점', '15~20점']
        df_trades['ScoreGroup'] = pd.cut(df_trades['entry_score'], bins=bins, labels=labels)

        grouped = df_trades.groupby('ScoreGroup').agg(
            거래수=('pnlcomm', 'count'),
            승리수=('pnlcomm', lambda x: (x > 0).sum()),
            총손익=('pnlcomm', 'sum'),
            평균손익=('pnlcomm', 'mean')
        ).fillna(0)

        grouped['거래수'] = grouped['거래수'].astype(int)
        grouped['승리수'] = grouped['승리수'].astype(int)
        grouped['승률(%)'] = np.where(grouped['거래수'] > 0, (grouped['승리수'] / grouped['거래수'] * 100).round(1), 0.0)

        print(grouped[['거래수', '승리수', '승률(%)', '총손익', '평균손익']].to_string())

        print("\n  [🔥 5~9점 구간 세부 점수별 성과 분석]")
        df_5_to_9 = df_trades[(df_trades['entry_score'] >= 5) & (df_trades['entry_score'] <= 9)]
        if not df_5_to_9.empty:
            detailed = df_5_to_9.groupby('entry_score').agg(
                거래수=('pnlcomm', 'count'),
                승리수=('pnlcomm', lambda x: (x > 0).sum()),
                총손익=('pnlcomm', 'sum'),
                평균손익=('pnlcomm', 'mean')
            ).fillna(0)

            detailed['거래수'] = detailed['거래수'].astype(int)
            detailed['승리수'] = detailed['승리수'].astype(int)
            detailed['승률(%)'] = np.where(detailed['거래수'] > 0, (detailed['승리수'] / detailed['거래수'] * 100).round(1), 0.0)
            print(detailed[['거래수', '승리수', '승률(%)', '총손익', '평균손익']].to_string())
        else:
            print("  - 5~9점 구간 거래 내역이 없습니다.")

        print("\n  [📅 연도별 성과 분석 (2019~2025)]")
        grouped_year = df_trades.groupby('close_year').agg(
            거래수=('pnlcomm', 'count'),
            승리수=('pnlcomm', lambda x: (x > 0).sum()),
            총손익=('pnlcomm', 'sum'),
            평균손익=('pnlcomm', 'mean')
        ).fillna(0)

        grouped_year['거래수'] = grouped_year['거래수'].astype(int)
        grouped_year['승리수'] = grouped_year['승리수'].astype(int)
        grouped_year['승률(%)'] = np.where(grouped_year['거래수'] > 0, (grouped_year['승리수'] / grouped_year['거래수'] * 100).round(1), 0.0)

        print(grouped_year[['거래수', '승리수', '승률(%)', '총손익', '평균손익']].to_string())
    else:
        print("\n  [INFO] 해당 기간 내 진입 조건을 만족한 거래가 없습니다.")

if __name__ == "__main__":
    main()
