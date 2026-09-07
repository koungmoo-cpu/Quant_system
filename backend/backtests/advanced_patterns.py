"""VCP/EP 패턴과 모멘텀 점수를 결합한 독립 백테스트."""

import warnings
from datetime import datetime

import backtrader as bt
import backtrader.analyzers as btanalyzers
import numpy as np
import pandas as pd
import yfinance as yf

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
    """단일 종목의 OHLCV 데이터프레임에 패턴과 스코어를 계산하여 반환"""
    df = df.copy()

    # 지표 계산
    df['SMA20'] = df['Close'].rolling(window=20).mean()
    df['Vol5D'] = df['Volume'].rolling(window=5).mean()
    df['Vol50D'] = df['Volume'].rolling(window=50).mean()

    # ATR (10일)
    high_low = df['High'] - df['Low']
    high_close = np.abs(df['High'] - df['Close'].shift())
    low_close = np.abs(df['Low'] - df['Close'].shift())
    ranges = pd.concat([high_low, high_close, low_close], axis=1)
    df['ATR10'] = np.max(ranges, axis=1).rolling(10).mean()
    df['ATR_pct'] = df['ATR10'] / df['Close']

    # --- 패턴 식별 ---
    # 1. Minervini VCP (변동성 축소 & 거래량 고갈)
    vcp_volatility = df['ATR_pct'] < 0.04
    vcp_volume = df['Vol5D'] < (df['Vol50D'] * 0.8)
    df['is_vcp'] = np.where(vcp_volatility & vcp_volume, 1.0, 0.0)

    # 2. Qullamaggie EP (Episodic Pivot: 10% 갭상승 & 거래량 폭발)
    gap_up = (df['Open'] / df['High'].shift(1)) - 1
    ep_gap = gap_up >= 0.10
    ep_volume = df['Volume'] > (df['Vol50D'] * 3)
    df['is_ep'] = np.where(ep_gap & ep_volume, 1.0, 0.0)

    # --- 스코어링 (총 20점 만점) ---
    # ① 상대강도 (1개월 모멘텀) [5점]
    mom_1m = df['Close'].pct_change(20)
    score_rs = np.where(mom_1m > 0.15, 5, np.where(mom_1m > 0.05, 3, 0))

    # ② 수급강도 (최근 5일 거래량 vs 20일 평균) [5점]
    vol20 = df['Volume'].rolling(20).mean()
    score_vol = np.where(df['Vol5D'] > vol20, 5, np.where(df['Vol5D'] > vol20 * 0.8, 2, 0))

    # ③ 이격도 (현재가 vs 20일선) [5점]
    # 이격이 0~5% 내외로 붙어있을 때 가장 높은 점수
    igyuk = df['Close'] / df['SMA20']
    score_ig = np.where((igyuk >= 1.0) & (igyuk <= 1.05), 5, np.where(igyuk > 1.05, 2, 0))

    # ④ 변동성 (ATR 비율) [5점]
    # 변동성이 낮을수록 안정적(수렴)이라 점수 부여
    score_atr = np.where(df['ATR_pct'] < 0.03, 5, np.where(df['ATR_pct'] < 0.05, 3, 0))

    df['TotalScore'] = score_rs + score_vol + score_ig + score_atr

    # NaN 제거 및 타입 변환
    df = df.dropna()
    return df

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
        self.signal_age   = {}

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
                self.signal_age[name]   = 0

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

            # ── 1. 예약 매수 처리 ──────────────────────────
            if self.pending_buy[name]:
                self.pending_buy[name] = False
                # 마켓 필터가 역전되었다 하더라도 예약된 매수는 그대로 실행 (또는 여기서 막아도 됨)
                # 여기서는 예약 당시 조건을 만족했으므로 매수 진행
                open_price = float(data.open[0])
                size       = int(FIXED_TRADE / open_price)
                cash       = self.broker.getcash()
                if size > 0 and cash >= size * open_price * (1 + COMMISSION):
                    self.buy(data=data, size=size, exectype=bt.Order.Market)
                    self.entry_price[name] = open_price
                    self.max_price[name]   = open_price
                    self.tp1_hit[name]     = False
                    # entry_score는 포지션 없을 때 조건을 만족한 당시의 점수로 고정됨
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
                    self.signal_age[name] = 0
                    continue

                is_vcp = data.is_vcp[0] == 1.0
                is_ep  = data.is_ep[0] == 1.0

                # 시장이 상승장(SPY > 10일선)일 때만 시그널 누적, 아니면 시그널 초기화
                # 요구사항: 5~8점 사이
                if market_bullish and (is_vcp or is_ep) and (5 <= score <= 8):
                    self.signal_age[name] += 1
                else:
                    self.signal_age[name] = 0

                # 3일 연속 유지 시 매수 예약
                if self.signal_age[name] >= 3:
                    self.pending_buy[name] = True
                    self.entry_score[name] = score
                    self.signal_age[name] = 0  # 예약 후 카운터 리셋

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
