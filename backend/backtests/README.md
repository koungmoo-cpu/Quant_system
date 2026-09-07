# Backtests

운영 API 및 실시간/가상 매매 코드와 독립적으로 실행하는 연구용 백테스트입니다.

프로젝트 루트에서 실행하세요.

```bash
python -m pip install -r backend/backtests/requirements.txt
python -m backend.backtests.signal_age --no-plot
python -m backend.backtests.advanced_patterns
```

`signal_age`의 headless 차트는 `backend/backtests/output/`에 저장됩니다. 이 출력
폴더는 소스 관리에서 제외됩니다.

`advanced_patterns`는 운영 스캐너와 동일한 `services/setup_engine.py` 판별기를
사용합니다. EP는 일봉만으로 촉매와 Opening Range High를 확인할 수 없으므로,
백테스트 결과는 “10% 이상 갭 + 거래량 3배 + 강한 종가” 일봉 근사치입니다.
실거래 전에는 뉴스 촉매와 장중 진입 조건을 별도로 검증해야 합니다.
