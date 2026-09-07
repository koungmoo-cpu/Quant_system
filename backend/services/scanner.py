import yfinance as yf
import pandas as pd
import json
import sys
import os

# backend 디렉토리를 path에 추가하여 config.py를 불러올 수 있게 함
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from services.setup_engine import evaluate_latest_setup, momentum_score

try:
    from config import settings
except ImportError:
    class MockSettings:
        pass
    settings = MockSettings()

def is_momentum_growth_stock(df: pd.DataFrame) -> tuple[bool, str]:
    """
    공통 유동성/가격 필터 (Pre-filter).

    ADR은 Qullamaggie와 Minervini 후보군에 동일하게 강제하지 않는다.
    변동성 적합성은 각 셋업 판별기가 독립적으로 판단한다.
    반환값: (통과여부, 탈락사유문자열)
    """
    if len(df) < 20:
        return False, "데이터 부족 (20일 미만)"
        
    average_price = df['Close'].tail(20).mean()
    dollar_vol_20 = (df['Close'] * df['Volume']).tail(20).mean()
    
    if average_price < 5:
        return False, f"가격 필터 미달 (현재 ${average_price:.2f}, 기준 $5)"
    if dollar_vol_20 < 15000000:
        return False, f"유동성 필터 미달 (현재 ${dollar_vol_20/1000000:.1f}M, 기준 $15M) - 호가창 얇음"
        
    return True, "통과"

def master_strategy_analyzer(ticker: str):
    """
    주어진 티커의 데이터를 분석하여 5가지 전략 중 하나로 분류하는 라우터
    """
    # Trend Template와 52주 기준을 안정적으로 계산할 수 있도록 휴장일과
    # 결측치를 감안해 2년 데이터를 요청한다.
    df = yf.download(ticker, period="2y", progress=False)
    
    if df.empty:
        return {'ticker': ticker, 'score': 0, 'strategy': 'Data Error', 'stop_loss': None, 'entry_pivot': None, 'details': ['데이터 오류']}
    
    # yfinance 최신 버전의 MultiIndex 컬럼 평탄화
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
        
    # [Pre-filter] 변동성/유동성 필터 적용 (무거운 안정주, 잡주 제외)
    is_valid_stock, filter_reason = is_momentum_growth_stock(df)
    if not is_valid_stock:
        return {
            'ticker': ticker, 
            'score': 0,
            'strategy': 'No Setup (Pre-filter)',
            'stop_loss': None, 
            'entry_pivot': None, 
            'details': [f"[사전 필터 탈락] {filter_reason}"]
        }

    score = momentum_score(df)
    setup = evaluate_latest_setup(df).to_dict()
    closes = df['Close'].astype(float)
    current_price = float(closes.iloc[-1])

    result = {
        'ticker': ticker,
        'score': score,
        **setup,
        'ret_5d': round((current_price / float(closes.iloc[-5]) - 1) * 100, 2) if len(closes) >= 5 else 0,
        'ret_10d': round((current_price / float(closes.iloc[-10]) - 1) * 100, 2) if len(closes) >= 10 else 0,
        'ret_20d': round((current_price / float(closes.iloc[-20]) - 1) * 100, 2) if len(closes) >= 20 else 0,
        # Keep all OHLCV values on the same completed daily-bar timestamp.
        'currentPrice': round(current_price, 2),
    }
    if result['entry_pivot'] is not None:
        result['entry_pivot'] = round(result['entry_pivot'], 2)
    if result['stop_loss'] is not None:
        result['stop_loss'] = round(result['stop_loss'], 2)
    return result

import concurrent.futures

def get_index_tickers():
    """
    S&P 500, Nasdaq 100, 다우 30 티커를 위키피디아에서 스크래핑하여 중복을 제거한 리스트 반환
    """
    try:
        # html5lib 또는 lxml 필요할 수 있으나 pandas 기본 리더 사용
        sp500 = pd.read_html('https://en.wikipedia.org/wiki/List_of_S%26P_500_companies')[0]['Symbol'].tolist()
        ndx = pd.read_html('https://en.wikipedia.org/wiki/Nasdaq-100')[4]['Ticker'].tolist()
        dji = pd.read_html('https://en.wikipedia.org/wiki/Dow_Jones_Industrial_Average')[1]['Symbol'].tolist()
        
        all_tickers = set(sp500 + ndx + dji)
        clean_tickers = [t.replace('.', '-') for t in all_tickers]
        return list(clean_tickers)
    except Exception as e:
        print(f"Error fetching index tickers: {e}")
        return ["AAPL", "MSFT", "NVDA", "TSLA", "AMZN", "META", "GOOGL"]

def fetch_single_ticker_1mo(ticker):
    """ThreadPoolExecutor에서 사용하기 위한 단일 티커 1개월 데이터 수집 함수"""
    try:
        df = yf.download(ticker, period="1mo", progress=False, threads=False)
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        df = df.dropna()
        if len(df) >= 10:
            return ticker, df
        return ticker, None
    except Exception:
        return ticker, None

def fast_pre_filter(tickers):
    """
    1차 깔때기 필터 (속도 최적화):
    ThreadPoolExecutor를 사용해 최근 1개월 데이터만 병렬 수집 후,
    최근 20일 평균 거래대금 1,500만 달러 이상 & 평균가격 $5 이상 종목만 필터링.
    """
    valid_tickers = []
    
    with concurrent.futures.ThreadPoolExecutor(max_workers=20) as executor:
        future_to_ticker = {executor.submit(fetch_single_ticker_1mo, t): t for t in tickers}
        for future in concurrent.futures.as_completed(future_to_ticker):
            ticker, df = future.result()
            if df is not None:
                try:
                    average_price = df['Close'].tail(20).mean()
                    dollar_vol_20 = (df['Close'] * df['Volume']).tail(20).mean()
                    
                    if average_price >= 5 and dollar_vol_20 >= 15000000:
                        valid_tickers.append(ticker)
                except Exception:
                    pass
                    
    return valid_tickers

def calculate_momentum_score(df: pd.DataFrame) -> int:
    """
    20점 만점 팩터 스코어링 엔진 (Phase 3)
    1. 상대강도 (5점)
    2. 수급 강도 (5점)
    3. 50일선 이격도 (5점)
    4. 변동성 축소 (5점)
    """
    return momentum_score(df)
