# Price Tracker

워뇨띠 투자 스타일 기반 한국 주식 관심종목 스토킹 대시보드.

**핵심 원칙**
- R:R 1:3 미만 종목은 등록 자체를 막는다
- 매수 타점 ±1% 근접 시 텔레그램 자동 알림
- 대시보드는 5분 안에 현황 파악 가능

전체 명세는 [wonyotti-stalker-spec.md](wonyotti-stalker-spec.md) 참고.

---

## 1. Setup (Windows)

```cmd
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
:: .env 편집 — DATABASE_URL (선택), TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
python -m src.database
```

## 2. 일상 운영

### 대시보드 실행
```cmd
scripts\run_dashboard.bat
```
브라우저에서 <http://localhost:8501> 접속.

### 일일 스냅샷 (장 마감 후)
```cmd
scripts\run_snapshot.bat
```
- 매일 **18:00 이후** 실행 권장 (pykrx 당일 종가 확정 시간)
- `price_history` upsert → 자동 상태전환(관찰중 → 타점근접) → 알림 체크 까지 일괄
- 로그: `logs/daily_snapshot_YYYYMMDD.log`
- 자동화는 [스케줄러 등록](#자동화-windows-작업-스케줄러) 참고

### 알림만 재평가
```cmd
python -m scripts.check_alerts
```
스냅샷 없이 현재 DB 기준으로 알림 트리거 재확인.

---

## 3. 설정

### 환경변수 (`.env`)
| 키 | 용도 | 기본값 |
|---|---|---|
| `DATABASE_URL` | DB 연결 문자열 | `sqlite:///data/stalker.db` |
| `TELEGRAM_BOT_TOKEN` | @BotFather 에서 발급 | (미설정 시 알림 스킵) |
| `TELEGRAM_CHAT_ID` | `getUpdates` 로 확인 | (미설정 시 알림 스킵) |

### 운영 값 (`config/config.yaml`)
알림 임계치, R:R 최소값, 근접도 색상 기준, pykrx rate-limit 등 **모든 운영 값은 여기 한 곳**. 코드 하드코딩 금지.

주요 키:
- `watchlist.rr_ratio_min: 3.0` — 이 값 미만이면 등록 시 확인 체크박스 강제
- `proximity.auto_transition_pct: 3.0` — 이내 진입 시 '타점근접' 자동 전환
- `alerts.cooldown_hours: 24` — 같은 알림 재발송 방지 쿨다운
- `alerts.triggers` — 근접_5pct / 근접_3pct / 터치 / 손절터치 임계

값 변경 후 Streamlit 은 페이지 새로고침하면 반영됩니다.

---

## 4. 프로젝트 구조

```
wonyotti-stalker/
├── src/
│   ├── database.py        SQLAlchemy 엔진 + WAL PRAGMA + session_scope
│   ├── models.py          ORM (Watchlist / PriceHistory / ObservationLog / Alert)
│   ├── config.py          config.yaml 로더 (lru_cache, dot-path get)
│   ├── data_collector.py  pykrx 래퍼 (rate-limit sleep 포함)
│   ├── analyzer.py        R:R · 근접도 계산
│   ├── watchlist.py       CRUD + R:R 게이트 검증
│   ├── snapshot.py        price_history upsert · 자동 상태전환
│   ├── notifier.py        텔레그램 단방향 발송 + 중복 방지
│   └── exporter.py        Excel 3시트 내보내기
├── app/
│   ├── main.py            Streamlit 홈 (KPI)
│   └── pages/
│       ├── 1_관심종목_관리.py
│       ├── 2_대시보드.py
│       ├── 3_종목_상세.py
│       ├── 4_관찰_히스토리.py
│       └── 5_설정.py
├── scripts/
│   ├── daily_snapshot.py  18:00 이후 실행 배치
│   ├── check_alerts.py    알림 체크 단독 실행
│   ├── run_snapshot.bat
│   └── run_dashboard.bat
├── config/config.yaml
├── tests/                 pytest (84개)
├── data/stalker.db        gitignore
├── exports/               Excel 내보내기
└── logs/                  스냅샷 로그
```

---

## 5. 테스트

```cmd
pytest
pytest tests/test_notifier.py -v
```
현재 84개 테스트, DeprecationWarning 0.

---

## 6. 자동화 (Windows 작업 스케줄러)

[`docs/scheduler-setup.md`](docs/scheduler-setup.md) 참고.

요약: 작업 스케줄러에서 **매일 18:30** 에 `scripts\run_snapshot.bat` 실행하도록 등록.

---

## 7. Troubleshooting

### `localhost` 접속 안 됨
포트까지 명시: **<http://localhost:8501>** (그냥 `localhost` 는 80 포트로 감)

### pykrx "KRX 로그인 실패" 경고
무시 가능. 공개 OHLCV 엔드포인트는 로그인 없이 작동함.

### 한글이 터미널에서 깨짐 (cp949)
```cmd
python -X utf8 -m scripts.daily_snapshot
```
또는 시스템 로케일을 UTF-8 로. 제공된 `.bat` 파일들은 이미 `chcp 65001` + `-X utf8` 적용됨.

### 텔레그램 발송 실패
1. 설정 페이지에서 "🧪 테스트 메시지 발송" 버튼으로 확인
2. 토큰/Chat ID 재확인 (Chat ID 는 봇과 대화 시작 후 `getUpdates` API 로 조회)
3. 네트워크/방화벽 (api.telegram.org)

---

## 8. 개발 원칙

1. **DB 접근은 SQLAlchemy ORM만** — raw SQL 금지 (PostgreSQL 이전 예정)
2. **DB URL 은 `DATABASE_URL` env** — 기본 `sqlite:///data/stalker.db`
3. **운영 값은 `config/config.yaml` 한 곳** — 코드 하드코딩 금지
4. **SQLite WAL 모드** — `database.py` 에서 PRAGMA 자동 설정
5. **pykrx rate-limit** — 종목당 0.3초 sleep (config)
6. **알림 중복 방지** — 같은 종목+타입 24h 내 1회
