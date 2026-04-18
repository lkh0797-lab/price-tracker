# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

**Wonyotti Stalker** — 워뇨띠 투자 스타일 기반 한국 주식 관심종목 스토킹 대시보드.
전체 명세는 [wonyotti-stalker-spec.md](wonyotti-stalker-spec.md)에 있다.

핵심 설계 원칙:
- R:R 1:3 미만 종목은 등록 자체를 막는다 (게이트 필수)
- 매수 타점 근접 시 텔레그램 자동 알림
- 대시보드는 매일 5분 안에 현황 파악 가능해야 한다

## Tech Stack

| 영역 | 선택 |
|------|------|
| 언어 | Python 3.10+ |
| DB | SQLite (`data/stalker.db`) |
| 데이터 수집 | pykrx |
| 대시보드 | Streamlit |
| 차트 | Plotly |
| 알림 | python-telegram-bot |
| 내보내기 | openpyxl |

## Commands

```bash
# 초기 환경 구성 (Windows)
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env   # 텔레그램 토큰 입력 후 저장
python -m src.database   # DB 스키마 생성

# 대시보드 실행
streamlit run app/main.py
# 또는
scripts\run_dashboard.bat

# 일일 스냅샷 수동 실행
python scripts/daily_snapshot.py
# 또는
scripts\run_snapshot.bat

# 테스트
pytest
pytest tests/test_analyzer.py  # 단일 테스트 파일
```

## Project Structure

```
wonyotti-stalker/
├── src/
│   ├── database.py        # SQLite 연결 + 스키마 생성 (journal_mode=WAL 필수)
│   ├── models.py          # dataclass 모델
│   ├── data_collector.py  # pykrx 래퍼
│   ├── watchlist.py       # 관심종목 CRUD
│   ├── analyzer.py        # R:R, 근접도 계산
│   ├── notifier.py        # 텔레그램 알림 (단방향 발송만, polling 없음)
│   └── exporter.py        # Excel 내보내기
├── app/
│   ├── main.py            # Streamlit 홈
│   └── pages/             # 파일명 앞 숫자가 사이드바 순서 결정
│       ├── 1_관심종목_관리.py
│       ├── 2_대시보드.py
│       ├── 3_종목_상세.py
│       ├── 4_관찰_히스토리.py
│       └── 5_설정.py
├── scripts/
│   ├── daily_snapshot.py  # 18:00 이후 실행 (장 마감 후 딜레이 고려)
│   └── check_alerts.py
├── config/config.yaml
├── data/stalker.db        # gitignore
└── exports/               # Excel 내보내기 결과
```

## Key Function Signatures

```python
# src/analyzer.py
def calculate_rr_ratio(buy_target: float, stop_loss: float, target_1: float) -> float:
    # R:R = (target_1 - buy_target) / (buy_target - stop_loss), 소수점 2자리

def calculate_proximity(current_price: float, buy_target: float) -> float:
    # (current - buy_target) / buy_target * 100

def classify_proximity_level(proximity_pct: float) -> str:
    # 'RED' (abs<=1%), 'ORANGE' (abs<=3%), 'YELLOW' (abs<=5%), 'GRAY' (else)

# src/data_collector.py
def get_stock_name(ticker: str) -> str: ...
def get_latest_close(ticker: str) -> tuple[float, str]: ...  # (종가, 날짜)
def get_ohlcv(ticker: str, start: str, end: str) -> pd.DataFrame: ...

# src/notifier.py
async def send_alert(chat_id: str, alert_type: str, stock_info: dict) -> bool: ...
```

## Critical Rules

1. **R:R 게이트**: `1_관심종목_관리.py`에서 R:R < 1:3이면 확인 체크박스 강제 표시 후에만 등록 가능
2. **pykrx rate limit**: 종목당 0.3초 sleep 필수. 당일 종가는 18:00 이후만 신뢰
3. **SQLite WAL 모드**: `database.py`에서 `PRAGMA journal_mode=WAL` 설정 (Streamlit + 배치 동시 실행 경합 방지)
4. **텔레그램 중복 방지**: 같은 종목 + 같은 알림 타입은 24시간 내 1회만 발송 (`alerts` 테이블로 체크)
5. **상태 자동 전환**: 현재가가 매수목표가 ±3% 진입 시 `status`를 '타점근접'으로 자동 변경
6. **Windows 배치파일**: `venv\Scripts\activate` 포함 필수

## DB Schema Highlights

- `watchlist.rr_ratio`: 저장 시 자동 계산 (`target_1 - buy_target) / (buy_target - stop_loss)`)
- `price_history`: UNIQUE(ticker, date) — upsert 패턴 사용
- `alerts.alert_type`: `'근접_5pct'` / `'근접_3pct'` / `'터치'` / `'손절터치'`
- `watchlist.thesis`: 최소 20자 검증 (DB 레벨 아닌 앱 레벨)

## Implementation Phases

1. **Phase 1** — 기초 인프라: `database.py`, `data_collector.py`, `requirements.txt`
2. **Phase 2** — 관심종목 CRUD + R:R 게이트 + `1_관심종목_관리.py` + pytest
3. **Phase 3** — 일일 스냅샷 배치 + `price_history` 저장
4. **Phase 4** — 대시보드 시각화 (`2_대시보드.py`, `3_종목_상세.py`, Plotly 캔들차트)
5. **Phase 5** — 텔레그램 알림 + 중복 방지
6. **Phase 6** — 히스토리 페이지 + Excel 내보내기 + 설정 페이지

각 Phase 완료 시 사용자에게 확인받고 다음 Phase로 진행한다.
