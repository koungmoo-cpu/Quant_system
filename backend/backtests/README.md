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
