# API protection

운영 환경에서는 다음 환경변수를 설정합니다.

- `API_WRITE_KEY`: 포트폴리오·관심종목·리스크 설정 변경 요청의 `X-API-Key`
- `CRON_SECRET`: `/api/cron/*` 요청의 `X-Cron-Secret`
- `ADMIN_API_KEY`: `/api/admin/*` 요청의 `X-Admin-Key`

키가 설정되지 않은 영역은 이전 버전과의 호환을 위해 인증 없이 동작합니다. 운영
배포에서는 세 값을 모두 설정해야 합니다. 브라우저에 포함되는 `VITE_API_WRITE_KEY`는
사용자 로그인 인증을 대체하지 않으므로, 다중 사용자 서비스로 전환할 때는 Firebase
Auth 또는 Cloud Run/IAP 기반 인증으로 교체해야 합니다.
