import yfinance as yf
from math import isfinite
from datetime import datetime, timedelta
import pytz

try:
    from services.trading_rules import (
        TrailingStopSystem,
        build_position_risk_levels,
        calculate_fixed_position_size,
    )
except ImportError:  # 프로젝트 루트에서 backend 패키지로 실행하는 경우
    from backend.services.trading_rules import (
        TrailingStopSystem,
        build_position_risk_levels,
        calculate_fixed_position_size,
    )


# ======================================================================
# 헬퍼 함수
# ======================================================================

def _extract_last_finite_price(series) -> float | None:
    """시리즈에서 마지막 유효(유한·양수) 가격을 안전하게 추출한다."""
    if series is None:
        return None
    try:
        if hasattr(series, "dropna"):
            series = series.dropna()
        if len(series) == 0:
            return None
        val = series.iloc[-1]
        if hasattr(val, "item"):
            val = val.item()
        price = float(val)
        return price if isfinite(price) and price > 0 else None
    except Exception:
        return None


def _extract_benchmark_prices(bench_data) -> tuple[float, float]:
    """SPY/QQQ 벤치마크 종가를 안전하게 추출한다 (유효하지 않으면 0.0)."""
    if bench_data is None or getattr(bench_data, "empty", True) or "Close" not in bench_data:
        return 0.0, 0.0
    close_data = bench_data["Close"]
    spy_val = _extract_last_finite_price(close_data["SPY"]) if "SPY" in close_data else None
    qqq_val = _extract_last_finite_price(close_data["QQQ"]) if "QQQ" in close_data else None
    return spy_val or 0.0, qqq_val or 0.0


# ======================================================================
# 실제 가상 매매 루프 실행 (Real Execution)
# ======================================================================

def execute_virtual_trading_cycle(db_connector):
    """중복 실행 락을 확보한 뒤 가상매매 사이클을 실행한다."""
    lock_owner = None
    if hasattr(db_connector, "acquire_virtual_cycle_lock"):
        lock_owner = db_connector.acquire_virtual_cycle_lock()
        if not lock_owner:
            print("⚠️ 다른 가상매매 사이클이 실행 중이어서 이번 실행을 건너뜁니다.")
            return {"status": "skipped", "reason": "cycle_locked"}
    try:
        _execute_virtual_trading_cycle(db_connector)
        return {"status": "success"}
    finally:
        if lock_owner and hasattr(db_connector, "release_virtual_cycle_lock"):
            db_connector.release_virtual_cycle_lock(lock_owner)


def _execute_virtual_trading_cycle(db_connector):
    """
    백엔드 스케줄러에서 호출되어 가상 매매 엔진 1사이클을 수행합니다.
    1. Auto-Sell 평가 및 처리
    2. Auto-Buy 평가 및 처리
    """
    try:
        from services.notifier import send_trade_alert
    except ImportError:
        from backend.services.notifier import send_trade_alert
    
    print("\n" + "="*50)
    print("🚀 [Virtual Trading Engine Cycle Started]")
    
    db = db_connector
    
    # 1. Risk Rules 로드
    risk_rules = db.get_risk_rules()
    min_score = risk_rules.get('min_factor_score', 8)
    auto_buy_enabled = risk_rules.get('auto_buy_enabled', False)
    auto_sell_enabled = risk_rules.get('auto_sell_enabled', False)
    take_profit_pct = risk_rules.get('take_profit_pct', 15.0)
    trailing_stop_pct = risk_rules.get('trailing_stop_pct', 70.0)
    initial_capital = float(risk_rules.get('initial_capital', 10_000_000.0))
    stop_loss_pct = float(risk_rules.get('stop_loss_pct', 5.0))
    max_positions = max(1, int(risk_rules.get('max_positions', 100)))
    fixed_position_amount = float(risk_rules.get('fixed_position_amount', 3000.0))
    print(
        f"▶ [RISK RULES]: Min Score={min_score}, Auto-Buy={auto_buy_enabled}, "
        f"Auto-Sell={auto_sell_enabled}, Max Positions={max_positions}, "
        f"Fixed Buy=${fixed_position_amount:,.2f}"
    )
    
    # 공통: 현재 KST 시각
    now_str = datetime.now(pytz.timezone("Asia/Seoul")).strftime("%Y-%m-%d")
    
    # 2. Process Exits (Auto-Sell)
    portfolio = db.get_virtual_portfolio()
    active_items = []
    
    if auto_sell_enabled and portfolio:
        print("\n▶ [EXIT LOG] Assessing current holdings...")
        # yfinance를 사용하여 실시간 주가 일괄 조회
        tickers = []
        for item in portfolio:
            raw_t = item.get('Ticker', item.get('ticker'))
            if raw_t:
                norm_t = str(raw_t).strip().upper()
                if norm_t and norm_t not in tickers:
                    tickers.append(norm_t)
        current_prices = {}
        high_prices = {}
        if tickers:
            try:
                # yf.download is efficient for multiple tickers
                data = yf.download(tickers, period="1d", progress=False)
                if not data.empty and 'Close' in data:
                    close_data = data['Close']
                    high_data = data['High'] if 'High' in data else None
                    if len(tickers) == 1:
                        series = close_data[tickers[0]] if hasattr(close_data, "columns") and tickers[0] in close_data.columns else close_data
                        price = _extract_last_finite_price(series)
                        if price is not None:
                            current_prices[tickers[0]] = price
                        if high_data is not None:
                            h_series = high_data[tickers[0]] if hasattr(high_data, "columns") and tickers[0] in high_data.columns else high_data
                            h_price = _extract_last_finite_price(h_series)
                            if h_price is not None:
                                high_prices[tickers[0]] = h_price
                    else:
                        for ticker in tickers:
                            if hasattr(close_data, "columns") and ticker in close_data.columns:
                                price = _extract_last_finite_price(close_data[ticker])
                                if price is not None:
                                    current_prices[ticker] = price
                            if high_data is not None and hasattr(high_data, "columns") and ticker in high_data.columns:
                                h_price = _extract_last_finite_price(high_data[ticker])
                                if h_price is not None:
                                    high_prices[ticker] = h_price
            except Exception as e:
                print(f"  - Error fetching prices via yfinance: {e}")

        # SPY, QQQ 조회 (Trade History 기록용)
        try:
            bench_data = yf.download(['SPY', 'QQQ'], period="1d", progress=False)
            spy_exit, qqq_exit = _extract_benchmark_prices(bench_data)
        except Exception:
            spy_exit, qqq_exit = 0.0, 0.0

        for item in portfolio:
            raw_ticker = item.get('Ticker', item.get('ticker'))
            if not raw_ticker:
                continue
            ticker = str(raw_ticker).strip().upper()
            if not ticker:
                continue
            
            try:
                entry_price = float(item.get('AvgPrice', 0))
                quantity = int(item.get('Quantity', 0))
            except (TypeError, ValueError):
                active_items.append(ticker)
                print(f"  - ⚠️ {ticker} 청산 판단 보류: 보유 데이터 형식 오류 (포지션 유지)")
                continue

            if not isfinite(entry_price) or entry_price <= 0 or quantity <= 0:
                if quantity > 0:
                    active_items.append(ticker)
                print(f"  - ⚠️ {ticker} 청산 판단 보류: 유효하지 않은 진입가/수량 (entry={entry_price}, qty={quantity})")
                continue

            current_price = current_prices.get(ticker)
            if current_price is None or not isfinite(current_price) or current_price <= 0:
                # 가격 누락은 본전이 아니다. 포지션과 슬롯을 유지하고 청산 판단을 보류한다.
                active_items.append(ticker)
                print(f"  - ⚠️ {ticker} 청산 판단 보류: 유효한 현재가 없음 (포지션 유지)")
                continue

            stored_stop = float(item.get('stop_price') or 0)
            stop_price, target_price = build_position_risk_levels(
                entry_price=entry_price,
                stop_loss_pct=stop_loss_pct,
                take_profit_pct=take_profit_pct,
                candidate_stop=None,
            )
            # 초기 진입 이후에는 손절선이 본전 또는 수익 구간까지 올라갈 수 있다.
            # 기존에 저장된 손절가가 최대 손절 한도(stop_loss_pct)보다 낮다면 한도선으로 끌어올려 보호한다.
            if isfinite(stored_stop) and stored_stop > 0:
                stop_price = max(stop_price, stored_stop)
            stored_target = float(item.get('target_price') or 0)
            if isfinite(stored_target) and stored_target > entry_price:
                target_price = stored_target
            
            system = TrailingStopSystem(entry_price=entry_price, quantity=quantity, take_profit_pct=take_profit_pct, trailing_stop_pct=trailing_stop_pct)
            # Restore state
            system.is_half_sold = bool(item.get('is_half_sold', False))
            system.stop_price = stop_price
            
            action = system.update(current_price, high_price=high_prices.get(ticker))
            
            if action in ['SELL_ALL', 'SELL_HALF']:
                sell_qty = max(1, quantity // 2) if action == 'SELL_HALF' else quantity
                reason = 'Take_Profit_50' if action == 'SELL_HALF' else ('Stop_Loss' if current_price < entry_price else 'Trailing_Stop')
                strategy_name = item.get('Strategy') or item.get('strategy') or 'AI_Setup'
                
                profit_loss = (current_price - entry_price) * sell_qty
                profit_rate = ((current_price - entry_price) / entry_price * 100) if entry_price > 0 else 0
                
                # 포트폴리오 업데이트를 먼저 수행하고 성공 시에만 거래 이력/알림을 기록해 중복 매도 방지
                remaining = quantity - sell_qty
                update_res = db.update_virtual_portfolio_item(
                    ticker=ticker,
                    quantity=remaining,
                    avgPrice=entry_price,
                    purchaseDate=item.get('PurchaseDate', ''),
                    strategy=strategy_name,
                    factor_score=item.get('factor_score', 0),
                    setup=item.get('setup', ''),
                    spy_entry=item.get('spy_entry', 0),
                    qqq_entry=item.get('qqq_entry', 0),
                    is_half_sold=system.is_half_sold if remaining > 0 else None,
                    stop_price=system.stop_price if remaining > 0 else None,
                    target_price=target_price,
                )
                if update_res != "success":
                    active_items.append(ticker)
                    print(f"  - ❌ {ticker} 청산 저장 실패({update_res}): 거래 기록 및 알림을 건너뜁니다.")
                    continue

                trade_data = {
                    "ticker": ticker,
                    "strategy": strategy_name,
                    "setup": item.get('setup', ''),
                    "entry_price": entry_price,
                    "exit_price": current_price,
                    "profit_loss": profit_loss,
                    "profit_rate": profit_rate,
                    "quantity": sell_qty,
                    "entry_date": item.get('PurchaseDate', ''),
                    "exit_date": now_str,
                    "exit_reason": reason,
                    "factor_score": item.get('factor_score', 0),
                    "spy_entry": item.get('spy_entry', 0),
                    "qqq_entry": item.get('qqq_entry', 0),
                    "spy_exit": spy_exit,
                    "qqq_exit": qqq_exit
                }
                
                # 기록
                db.add_virtual_trade(trade_data)
                
                if remaining > 0:
                    active_items.append(ticker)
                    print(f"  - ✅ {ticker} [SELL_HALF] 1차 익절 (잔여 {remaining}주)")
                    send_trade_alert(
                        side="SELL",
                        ticker=ticker,
                        company_name=item.get('Name', item.get('name', ticker)),
                        price=current_price,
                        quantity=sell_qty,
                        strategy=strategy_name,
                        reason="목표가 도달에 따른 50% 익절",
                        profit_loss=profit_loss,
                        profit_rate=profit_rate,
                        remaining_quantity=remaining,
                    )
                else:
                    print(f"  - 🛑 {ticker} [{action}] 전략 청산 완료")
                    send_trade_alert(
                        side="SELL",
                        ticker=ticker,
                        company_name=item.get('Name', item.get('name', ticker)),
                        price=current_price,
                        quantity=sell_qty,
                        strategy=strategy_name,
                        reason=reason,
                        profit_loss=profit_loss,
                        profit_rate=profit_rate,
                        remaining_quantity=0,
                    )
            else:
                active_items.append(ticker)
                # 트레일링 스탑 상태 (stop_price 상승) 지속 업데이트
                db.update_virtual_position_state(
                    ticker,
                    is_half_sold=system.is_half_sold,
                    stop_price=system.stop_price,
                    target_price=target_price,
                )
                
    else:
        # 매도 스킵 (그래도 active_items는 집계해야 빈 슬롯 계산 가능)
        for item in portfolio:
            t = item.get('Ticker', item.get('ticker'))
            if t and int(item.get('Quantity', 0) or 0) > 0:
                active_items.append(str(t).strip().upper())
    
    # 3. Process Entries (Auto-Buy)
    print("\n▶ [ENTRY LOG] Scanning for new setups...")
    max_slots = max_positions
    available_slots = max(0, max_slots - len(active_items))

    market_status = db.get_market_status() or {}
    recommended_exposure = float(market_status.get('recommended_exposure', 50))
    recommended_exposure = min(100.0, max(0.0, recommended_exposure))
    realized_pnl = sum(
        val for trade in db.get_virtual_trade_history()
        if isfinite(val := float(trade.get('profit_loss', 0) or 0))
    )
    account_equity = max(0.0, initial_capital + realized_pnl)
    exposure_cap = account_equity * recommended_exposure / 100.0
    refreshed_portfolio = db.get_virtual_portfolio()
    committed_capital = sum(
        cost for item in refreshed_portfolio
        if item.get('Ticker', item.get('ticker'))
        and isfinite(cost := float(item.get('AvgPrice', 0) or 0) * int(item.get('Quantity', 0) or 0))
        and cost > 0
    )
    available_capital = max(0.0, exposure_cap - committed_capital)
    
    if not auto_buy_enabled:
        print("  - ⚠️ 자동매수가 비활성화되어 있어 신규 진입을 건너뜁니다.")
    elif available_slots > 0:
        setups = db.get_latest_detected_setups()
        if setups and 'items' in setups:
            last_scanned = setups.get('last_scanned_at', '')
            try:
                scan_dt = datetime.fromisoformat(last_scanned.replace('Z', '+00:00'))
                kst = pytz.timezone("Asia/Seoul")
                if scan_dt.tzinfo is None:
                    scan_dt = kst.localize(scan_dt)
                is_recent = (datetime.now(kst) - scan_dt.astimezone(kst)) < timedelta(hours=48)
            except Exception:
                is_recent = False
                
            if not is_recent:
                print("  - ⚠️ 최근 스캔 데이터가 48시간 이상 지났습니다. (스킵)")
            else:
                active_set = {t.upper() for t in active_items}
                raw_candidates = [
                    c for c in setups['items']
                    if c.get('signal') == 'BUY'
                    and c.get('score', 0) >= min_score
                    and c.get('ticker')
                    and str(c.get('ticker')).strip().upper() not in active_set
                ]
                raw_candidates.sort(key=lambda x: x.get('score', 0), reverse=True)
                seen_candidates = set()
                candidates = []
                for c in raw_candidates:
                    norm_t = str(c.get('ticker')).strip().upper()
                    if norm_t not in seen_candidates:
                        seen_candidates.add(norm_t)
                        candidates.append(c)
                
                bought = candidates[:available_slots]
                
                if bought:
                    # SPY, QQQ 진입가 가져오기
                    try:
                        bench_data = yf.download(['SPY', 'QQQ'], period="1d", progress=False)
                        spy_entry, qqq_entry = _extract_benchmark_prices(bench_data)
                    except Exception:
                        spy_entry, qqq_entry = 0.0, 0.0

                    for b in bought:
                        ticker = str(b.get('ticker', '')).strip().upper()
                        if not ticker or ticker in active_set:
                            continue
                        price = float(b.get('currentPrice') or b.get('current_price') or 0)
                        if not isfinite(price) or price <= 0:
                            print(f"  - ⚠️ {ticker} 제외: 유효한 진입 가격이 없습니다.")
                            continue

                        stop_price, target_price = build_position_risk_levels(
                            entry_price=price,
                            stop_loss_pct=stop_loss_pct,
                            take_profit_pct=take_profit_pct,
                            candidate_stop=float(b.get('stop_loss') or 0),
                        )
                        qty = calculate_fixed_position_size(
                            entry_price=price,
                            fixed_position_amount=fixed_position_amount,
                            available_capital=available_capital,
                        )
                        if qty <= 0:
                            print(
                                f"  - ⚠️ {ticker} 제외: ${fixed_position_amount:,.2f} "
                                "고정 매수금액 또는 노출 한도가 부족합니다."
                            )
                            continue

                        buy_strategy = b.get('strategy') or b.get('Strategy') or 'AI_Setup'
                        buy_res = db.update_virtual_portfolio_item(
                            ticker=ticker,
                            quantity=qty,
                            avgPrice=price,
                            purchaseDate=now_str,
                            strategy=buy_strategy,
                            factor_score=b.get('score', 0),
                            setup=b.get('ai_summary', ''),
                            spy_entry=spy_entry,
                            qqq_entry=qqq_entry,
                            is_half_sold=False,
                            stop_price=stop_price,
                            target_price=target_price,
                        )
                        if buy_res != "success":
                            print(f"  - ❌ {ticker} 신규 매수 저장 실패({buy_res}): 알림을 건너뜁니다.")
                            continue
                        active_set.add(ticker)
                        active_items.append(ticker)
                        available_capital -= qty * price
                        print(f"  - ✅ 신규 매수: {ticker} ({qty}주 @ ${price:.2f}, Score: {b.get('score', 0)})")
                        conditions = b.get('conditions') or []
                        setup_reason = (
                            "\n".join(str(condition) for condition in conditions)
                            or b.get('ai_summary')
                            or b.get('setup')
                            or "확정 BUY 셋업 및 최소 점수 통과"
                        )
                        send_trade_alert(
                            side="BUY",
                            ticker=ticker,
                            company_name=b.get('name', ticker),
                            price=price,
                            quantity=qty,
                            strategy=b.get('strategy', 'AI_Setup'),
                            reason=str(setup_reason),
                            target_price=target_price,
                            stop_price=stop_price,
                        )
                else:
                    print(f"  - 최소 점수({min_score}점)를 통과한 신규 진입 대상 종목이 없습니다.")
    else:
        print("  - 가용 슬롯이 0개입니다. (신규 진입 스킵)")
        
    print("="*50 + "\n")
