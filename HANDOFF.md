# HANDOFF — 퀀트 자동매매 시스템 점검 및 안정화 기록

- **작성 시각**: 2026-12-31
- **대상 저장소**: `/Users/simon/Desktop/Quant_System` (`master`, 기준 커밋 `4bba4da`)
- **시스템 성격**: 미국 주식(S&P 500 / Nasdaq 100 / Dow 30) 대상 Minervini(VCP, Power Play, Pullback) 및 Qullamaggie(EP, Breakout) 셋업 스캐너 + Firestore 기반 **가상(모의) 자동매매** 대시보드 (FastAPI + React/Vite). 실제 증권사 주문 API는 연동되어 있지 않음.

---

## 1. 현재 작업 목표

이전 AI 모델(GPT Astra 6.3 High)이 점검·수정 중 중단한 미커밋 작업을 인수인계받아 검증하고, 백엔드·가상매매 엔진·성과 집계·DB·알림 전반의 추가 결함을 점검·수정 및 테스트하여 모의투자 실행 안정성을 확보한다.

---

## 2. 기존 모델의 작업 상태 (인수인계 시점)

| 분류 | 항목 | 상태 |
|---|---|---|
| 수정됨 → 이번 턴에 검증 완료 | `backend/services/trading_rules.py` — `NaN`/`inf` 시세 방어, `SELL_HALF` 즉시 70% 이익 보호 트레일링 스탑 적용, `current_price <= stop_price` 경계 수정 | 통과 (`test_trading_rules.py`) |
| 수정됨 → 이번 턴에 검증 완료 | `backend/virtual_trading_loop.py` — 단일 티커 DataFrame 슬라이싱, 결측 시세 시 본전 오인 청산 방지 및 슬롯 유지, 비유한 진입가 차단 | 통과 (`test_virtual_trading_loop.py`) |
| 수정됨 → 이번 턴에 검증 완료 | `frontend/src/services/performance.ts`, `PerformanceStats.tsx/css`, `useStore.ts`, `frontend/tests/performance.test.mjs` — 가상/실전 성과 엔드포인트 분리, 응답 스키마 검증, 30초 타임아웃/AbortController, CSV 수식 주입 이스케이프 | 통과 (`node --test` 9건 + `npm run build`) |
| 신규 발견 및 수정 완료 | 아래 3~4절 참고 (`main.py`, `virtual_trading_loop.py`, `performance.py`, `db_connector.py`, `notifier.py`) | 통과 (백엔드 45건, 프론트 9건) |

---

## 3. 발견된 오류 및 해결 방법 (이번 인수인계 작업)

### 1차 점검 수정
1. **`backend/main.py` — 단일 보유 종목 조회 시 `NameError: name 'pd' is not defined` (치명적)**
   - 원인: `import pandas as pd`가 `export_portfolio`/`export_trades` 내부에만 지역 임포트되어 있어, `get_portfolio()` 및 `get_virtual_portfolio()`에서 보유 종목이 1개일 때 `isinstance(series, pd.DataFrame)`에서 `NameError` 발생(내부 `except`에 의해 현재가/10MA/20MA가 전부 `0.0`으로 덮임).
   - 해결: 모듈 최상단에 `import pandas as pd` 추가.
2. **`backend/main.py` — `/api/portfolio/close` 에러 코드 은폐 및 입력 검증 누락, `/api/virtual/portfolio/close` 상태 불일치**
   - 원인: `close_portfolio`의 `except Exception`이 `HTTPException(404/400)`을 잡아 `500`으로 변환했고, `PortfolioCloseReq`에 `sell_price > 0`, `sell_quantity >= 1` 검증이 없었음. `close_virtual_position`은 거래 이력을 먼저 기록하고 포트폴리오 업데이트 실패 여부를 검사하지 않아 중복 매도 이력 위험 존재.
   - 해결: `PortfolioCloseReq` 검증 추가, `db.db is None` 시 `503`, `except HTTPException: raise` 추가. `close_virtual_position`은 티커 대문자 정규화 + 포트폴리오 업데이트 성공(`"success"`) 확인 후에만 `add_virtual_trade` 기록.
3. **`backend/virtual_trading_loop.py` — 멀티 티커 부분 결측, 중복 매수, DB 쓰기 실패 시 중복 매도 위험**
   - 해결: `_extract_last_finite_price` / `_extract_benchmark_prices` 헬퍼 도입, 보유 레코드 유효성 검증, 티커 대문자 정규화 및 동일 사이클 중복 진입 차단, 포트폴리오 업데이트 성공 확인 후 거래 기록 및 Discord 알림 전송, `realized_pnl`/`committed_capital` 비유한 값 방어.
4. **`backend/services/performance.py` — MDD 왜곡, CAGR 오버플로우, 입력 딕셔너리 변조, `| Unknown` 전략 라벨**
   - 해결: 입력 딕셔너리 복사본 사용, `Peak_Equity = np.maximum(initial_capital, df["Equity"].cummax())`로 기준 고점 고정, CAGR 오버플로우/비유한 값 안전 처리, `market_status == "Unknown"`일 때 라벨에서 생략.
5. **`backend/services/db_connector.py` — Firestore 배치 500건 제한 초과 위험 및 비유한 float 저장**
   - 해결: 450건 단위 배치 분할 커밋 적용, `_safe_float`로 비유한 숫자 정제.
6. **`backend/services/notifier.py` — Discord Webhook 무제한 대기 위험**
   - 해결: `timeout=10` 명시.

### 2차 라이브 웹 점검(`https://quant-system-six.vercel.app/`) 기반 추가 수정
7. **가상매매 10%~23.7% 과다 손절 원인 수정 (`trading_rules.py`, `virtual_trading_loop.py`, `setup_engine.py`)**
   - 원인: `build_position_risk_levels()`가 전략 손절가(`candidate_stop`, 예: `-14%`)를 `stop_loss_pct(5%)`보다 낮더라도 그대로 채택했고, 기존 보유 포지션도 낮은 `stored_stop`을 유지함. 또한 `setup_engine.py`에서 갭상승 시 `stop_loss >= entry_pivot`(예: `GEN` Entry `$33.40`, Stop `$33.76`)이 생성되는 버그 존재.
   - 해결: `build_position_risk_levels()`에서 `max(default_stop, candidate_stop)` 적용해 최대 손절 한도(`stop_loss_pct`) 초과 차단, 기존 보유 포지션에도 `max(stop_price, stored_stop)` 적용, `setup_engine.py`에서 `stop_loss < entry_pivot` 불변식 보장.
8. **익절 시 최대 이익 미반영 원인 수정 (`trading_rules.py`, `virtual_trading_loop.py`)**
   - 원인: 배포 중인 구버전 백엔드는 `SELL_HALF` 시 `stop_price`를 본전(`entry_price`)으로 내려 이익을 모두 반납할 수 있었고, 종가(`Close`)만 조회해 장중 고점(`High`) 기준 트레일링 방어선 상향이 누락됨.
   - 해결: `SELL_HALF` 즉시 이익의 70% 보호 + `yf.download`의 장중 `High`를 트레일링 워터마크 상향에만 반영(`update(current_price, high_price=...)`, 체결가는 실제 `current_price` 유지).
9. **웹 화면 데이터 미표시 / 오표시 수정 (`App.tsx`, `useStore.ts`, `VirtualTrading.tsx`, `StockCard.tsx`)**
   - 해결: 스캐너/즐겨찾기/가상포트폴리오/가상거래내역 로딩 상태 추가, USD 통일 및 `$0.00`→`시세 없음` 처리, 라벨 줄바꿈 수정, `StockCard` 브리핑 렌더링 및 `API_BASE` 통일.

### 3차 전략 확장 및 `Manual`/`수동` 오표시 수정
10. **볼린저밴드 스퀴즈 돌파 + 눌림목 매수(`BUY`) 추가 (`setup_engine.py`)**
    - `add_indicators()`에 20일 볼린저밴드(`BB_MID`, `BB_UPPER`, `BB_LOWER`, `BB_WIDTH`, `BB_WIDTH_MEAN60`) 추가.
    - `detect_bollinger_squeeze()` (`Bollinger Band - Squeeze Breakout`): 상승 추세(Trend Template) + 10거래일 내 밴드폭 수축(≤15% 및 60일 평균의 85% 이하) + 거래량 1.3배 이상 동반 상단밴드 양봉 돌파 시 `BUY` 반환(자동매수 포함), 근접/거래량 대기 시 `WATCH` 반환. 10%+ EP 갭상승은 `detect_ep`에 양보.
    - `detect_pullback()` (`Minervini-inspired Pullback Bounce`): 상승 추세 내 10/20/50일선 눌림목 지지 후 전일 고점 돌파 + 거래량 1.2배 이상 동반 양봉 반등 시 `BUY` 반환(자동매수 포함), 조건 미달 초기 반등은 기존대로 `WATCH` 유지.
11. **웹사이트 `Manual`/`수동` 오표시 수정 (`useStore.ts`, `virtual_trading_loop.py`, `PortfolioTable.tsx`, `main.py`)**
    - 원인: `fetchVirtualPortfolio()`가 대문자 `Strategy`만 읽고 누락/소문자일 때 무조건 `'Manual'`로 폴백했고, `virtual_trading_loop.py`가 빈 문자열 전략을 걸러내지 못함. 또한 관심종목 폴백 문구가 `"관심종목 (수동 추가)"`로 고정되어 있었음.
    - 해결: `Strategy || strategy || setup || 'AI_Setup'` 우선순위로 매핑하고(`PortfolioTable`은 `'미분류'`), `virtual_trading_loop.py`에서 빈 전략 문자열 방지, 관심종목 폴백 문구를 `"관심종목 (셋업 대기)"`로 변경.

### 4차 수익 구간 트레일링 이익 보호 및 합산 순손익 표시
12. **1차 익절(+15%) 전 수익 보호 트레일링 방어선 추가 (`trading_rules.py`)**
    - `+8%` 이상(또는 `take_profit_pct * 60%`) 수익 구간 진입 시 고점 수익의 `50%` 선까지 `stop_price`를 자동 상향(`entry + (peak - entry) * 0.50`). 이후 방어선 이탈 시 손실 전환 전 `Trailing_Stop`으로 전량 이익 보전 매도.
    - 기존 5% 최대 손절 한도 보정과 결합해 보유 중인 과다 손실 종목은 -5% 한도로 정리되고, `+8% ~ +14.9%` 수익 종목(`DGX`, `ADP`, `CAH`, `PLTR`, `ICE` 등)은 수익 반납을 방지.
13. **전체 합산 순손익 카드 추가 (`VirtualTrading.tsx`)**
    - 보유 평가손익(미실현) 옆에 `전체 합산 순손익 (실현+평가)` 카드를 추가해 실현손익과 평가손익을 합친 실제 순손익을 한눈에 확인 가능하도록 개선.

---

## 4. 변경된 파일 목록

### 이전 모델(미커밋) + 이번 작업 통합
- `backend/main.py` (이번 작업 수정)
- `backend/virtual_trading_loop.py` (이전 모델 + 이번 작업 보강)
- `backend/services/trading_rules.py` (이전 모델 수정, 검증 완료)
- `backend/services/performance.py` (이번 작업 수정)
- `backend/services/db_connector.py` (이번 작업 수정)
- `backend/services/notifier.py` (이번 작업 수정)
- `backend/tests/test_trading_rules.py` (이전 모델 수정, 검증 완료)
- `backend/tests/test_virtual_trading_loop.py` (이전 모델 + 이번 작업 테스트 추가)
- `backend/tests/test_db_connector.py` (이번 작업 테스트 추가)
- `backend/tests/test_performance.py` (이번 작업 신규)
- `backend/tests/test_api_portfolio.py` (이번 작업 신규)
- `frontend/src/components/PerformanceStats.tsx` / `.css` (이전 모델 수정, 검증 완료)
- `frontend/src/services/performance.ts` (이전 모델 신규, 검증 완료)
- `frontend/src/store/useStore.ts` (이전 모델 수정, 검증 완료)
- `frontend/tests/performance.test.mjs` (이전 모델 신규, 검증 완료)
- `HANDOFF.md` (이번 작업 신규)

---

## 5. 테스트 명령어 및 실제 결과

```bash
# 1. 백엔드 문법 검사 + 전체 단위/통합 테스트 + 셋업 엔진 테스트
cd backend && ../.venv/bin/python -m py_compile main.py virtual_trading_loop.py services/trading_rules.py services/setup_engine.py services/performance.py services/db_connector.py services/notifier.py && ../.venv/bin/python -m unittest discover -s tests -v
# 결과: unittest 50건 + test_setup_engine 11건 = 총 61건 통과 (경고 0건)

# 2. 프론트엔드 단위 테스트 + TypeScript 타입체크 및 프로덕션 빌드
cd frontend && node --test tests/performance.test.mjs && npm run build
# 결과: 9 pass, 0 fail / tsc -b && vite build 성공
```

---

## 6. 미완료·미검증 항목 및 남아 있는 위험 요소

- **실제 외부 연동 미검증 (샌드박스 네트워크/ADC 미연결)**:
  - 실제 Google Cloud Firestore 연결·트랜잭션 락 경합 테스트 및 실제 `yfinance` 실시간 시세 조회는 로컬 샌드박스(네트워크 차단·ADC 없음) 환경으로 인해 Mock 기반으로만 검증함.
  - 실제 Cloud Run / Cloud Scheduler 배포 환경의 환경변수(`API_WRITE_KEY`, `CRON_SECRET`, `ADMIN_API_KEY`, `DISCORD_WEBHOOK_URL`) 설정 여부 미확인.
- **남아 있는 위험 요소**:
  1. `backend/main.py` CORS가 `allow_origins=["*"]`로 열려 있고, 보안 키(`API_WRITE_KEY`, `CRON_SECRET`, `ADMIN_API_KEY`) 미설정 시 인증 없이 동작함(운영 배포 전 필수 설정 필요).
  2. `backend/main.py`의 `get_ai_catalyst_insight` 함수 하단(약 290~350행)에 도달 불가능한 죽은 코드가 남아 있음(기능 영향 없어 보수적으로 유지).
  3. 가상매매 엔진에 **일일 최대 손실 제한(Daily Loss Limit)**, **수수료·슬리피지 모델링**, **긴급 매매 중단(Kill Switch) 전용 API**는 아직 구현되어 있지 않음(현재는 `auto_buy_enabled` / `auto_sell_enabled` 토글로 제어).
  4. 루트 디렉터리에 과거 실험용 스크립트/CSV(`patch_app*.py`, `test_empty*.py`, `factor_analysis_report.csv` 등)가 untracked 상태로 다수 존재하므로 커밋 시 선별 필요.
  5. `backend/investing_db.sqlite`가 git에 추적 중이며, `frontend/.env.production`도 추적 중임(민감 키 포함 여부 정기 점검 필요).

---

## 7. 다음 작업 순서 (권장)

1. `git diff` 및 untracked 파일 정리 후 검증된 변경사항 커밋 (실험용 `patch_*.py`/`test_empty*.py` 제외).
2. 스테이징/로컬 네트워크 환경에서 실제 Firestore ADC + `yfinance`로 `/api/cron/virtual-loop` 1회 드라이런 검증 (`auto_buy_enabled=False`, `auto_sell_enabled=False`로 시작 후 단계적 활성화).
3. 운영 배포 시 `API_WRITE_KEY`, `CRON_SECRET`, `ADMIN_API_KEY` 설정 및 CORS 도메인 제한 적용.
4. 추후 실거래 전환 시: 증권사 API 연동, 수수료/슬리피지 반영, 일일 최대 손실 제한, 주문 상태 머신(미체결/부분체결/취소) 및 모의/실거래 환경 물리적 분리 구현.
