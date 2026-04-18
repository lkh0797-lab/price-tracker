# 종목 스토킹 대시보드 (Wonyotti Stalker) — 프로젝트 스펙

## 0. 이 문서의 목적
이 문서는 Claude Code에게 전달하는 **프로젝트 빌드 명세서**다.
이 문서를 읽고 아래 명세대로 구현한다. 구현 중 판단이 모호한 지점은 **한국 주식 실전 투자자의 관점**에서 보수적으로 결정한다.

---

## 1. 프로젝트 비전

### 1.1 배경 (투자 철학)
슈퍼개미 워뇨띠 추정 투자 방식:
- 자기에게 유리한 매수 타점이 올 때까지 **집요하게 추적 관찰**
- 시점이 오면 **기계적으로 매수**
- 손익비 **1:3 이상**, 손절가 명확, **의미있는 지지라인** 매수
- **CAN SLIM, VCP 패턴**의 피라미딩(올라가며 추가매수)도 병행

### 1.2 이 툴이 해결하는 문제
> **"좋은 종목을 발굴해도 타점 오기 전에 잊어버린다"**
> **"매수 타이밍에 감정이 개입해서 규칙이 무너진다"**

### 1.3 핵심 설계 원칙
1. **R:R 1:3 미만은 등록 자체를 막는다** (기계적 규칙 강제)
2. **관찰 시간을 시각화**해서 집요함을 지원한다
3. **타점 근접 시 강제 알림**으로 잊어버릴 수 없게 한다
4. 대시보드는 **매일 5분 안에 현황 파악** 가능해야 한다

---

## 2. 기술 스택

| 영역 | 선택 | 근거 |
|------|------|------|
| 언어 | Python 3.10+ | pykrx 호환, 사용자 기존 경험 |
| DB | SQLite | 가볍고 포터블, Python 기본 내장 |
| 데이터 수집 | pykrx | KRX 공식 데이터, 한국 주식 표준 |
| 대시보드 | Streamlit | 인터랙티브, 빠른 반복 개발 |
| 차트 | Plotly | 캔들차트, 수평선 오버레이 용이 |
| 알림 | python-telegram-bot | 안정적, 모바일 즉시 수신 |
| 내보내기 | openpyxl | 기존 매매일지(올원스톡-원본모음.xlsx) 호환 |
| 환경 | Windows 10/11 | 사용자 개발 환경 |

---

## 3. 프로젝트 구조

```
wonyotti-stalker/
├── README.md
├── requirements.txt
├── .env.example                 # 텔레그램 토큰 예시
├── .gitignore
│
├── config/
│   └── config.yaml              # 알림 임계치, 타임존 등
│
├── src/
│   ├── __init__.py
│   ├── database.py              # SQLite 연결 + 스키마 생성
│   ├── models.py                # ORM 또는 dataclass 모델
│   ├── data_collector.py        # pykrx 래퍼 (종목명, 종가 조회)
│   ├── watchlist.py             # 관심종목 CRUD 로직
│   ├── analyzer.py              # R:R, 근접도 계산
│   ├── notifier.py              # 텔레그램 알림 발송
│   └── exporter.py              # Excel 내보내기
│
├── app/
│   ├── main.py                  # Streamlit 진입점 (홈)
│   └── pages/
│       ├── 1_관심종목_관리.py
│       ├── 2_대시보드.py
│       ├── 3_종목_상세.py
│       ├── 4_관찰_히스토리.py
│       └── 5_설정.py
│
├── scripts/
│   ├── daily_snapshot.py        # 일일 종가 수집 배치
│   ├── check_alerts.py          # 알림 체크 (스냅샷 후 호출)
│   ├── run_dashboard.bat        # Streamlit 실행 배치파일
│   └── run_snapshot.bat         # 일일 스냅샷 배치파일
│
├── data/
│   └── stalker.db               # SQLite (gitignore)
│
└── exports/                     # Excel 내보내기 결과
```

---

## 4. 데이터베이스 스키마

### 4.1 `watchlist` (관심종목)
| 컬럼 | 타입 | 설명 |
|------|------|------|
| id | INTEGER PK | |
| ticker | TEXT NOT NULL UNIQUE | 종목코드 (예: 005930) |
| name | TEXT NOT NULL | 종목명 |
| observation_start | DATE NOT NULL | 관찰 시작일 |
| buy_target | REAL NOT NULL | 매수 목표가 |
| stop_loss | REAL NOT NULL | 손절가 |
| target_1 | REAL NOT NULL | 1차 목표가 |
| target_2 | REAL | 2차 목표가 (선택) |
| rr_ratio | REAL | R:R = (target_1 - buy_target) / (buy_target - stop_loss) |
| thesis | TEXT NOT NULL | 매수 근거 (최소 20자) |
| pattern_type | TEXT | 'VCP' / 'CAN_SLIM' / '지지선' / '신고가' / '기타' |
| status | TEXT NOT NULL | '관찰중' / '타점근접' / '매수완료' / '이탈' / '보류' |
| created_at | TIMESTAMP | |
| updated_at | TIMESTAMP | |

### 4.2 `price_history` (가격 이력)
| 컬럼 | 타입 | 설명 |
|------|------|------|
| id | INTEGER PK | |
| ticker | TEXT NOT NULL | |
| date | DATE NOT NULL | |
| open | REAL | |
| high | REAL | |
| low | REAL | |
| close | REAL NOT NULL | |
| volume | INTEGER | |
| | UNIQUE(ticker, date) | |

### 4.3 `observation_log` (관찰 이벤트)
| 컬럼 | 타입 | 설명 |
|------|------|------|
| id | INTEGER PK | |
| watchlist_id | INTEGER FK | |
| date | DATE NOT NULL | |
| event_type | TEXT | '근접' / '터치' / '이탈' / '메모' / '상태변경' |
| price | REAL | |
| note | TEXT | |

### 4.4 `alerts` (알림 이력)
| 컬럼 | 타입 | 설명 |
|------|------|------|
| id | INTEGER PK | |
| watchlist_id | INTEGER FK | |
| sent_at | TIMESTAMP | |
| alert_type | TEXT | '근접_5pct' / '근접_3pct' / '터치' / '손절터치' |
| message | TEXT | |
| delivery_status | TEXT | 'sent' / 'failed' |

---

## 5. 핵심 기능 명세

### 5.1 관심종목 등록 게이트 🔒
**페이지: `1_관심종목_관리.py`**

입력 필드:
- 종목코드 → 입력 시 pykrx로 종목명 자동 조회
- 매수 목표가, 손절가, 1차 목표가 (필수), 2차 목표가 (선택)
- 매수 근거 (textarea, 20자 이상)
- 패턴 타입 (select box)

등록 시 검증:
1. **R:R 자동 계산**: `(target_1 - buy_target) / (buy_target - stop_loss)`
2. **R:R 1:3 미만이면 빨간 경고 표시**
   - "이 트레이드는 R:R {계산값}으로 1:3 기준 미달입니다. 그래도 등록하시겠습니까?" 확인 체크박스 강제
3. `buy_target > stop_loss` 검증
4. `target_1 > buy_target` 검증
5. 매수 근거 20자 미만이면 등록 불가

### 5.2 대시보드 뷰 📊
**페이지: `2_대시보드.py`**

상단 KPI:
- 전체 관심종목 수
- 타점 근접 종목 수 (±3%)
- 평균 관찰 기간
- 오늘 알림 수

메인 테이블 (정렬: 매수 타점 근접도 순):
| 종목명 | 현재가 | 매수목표가 | 근접도(%) | R:R | 관찰일수 | 패턴 | 상태 |

근접도 색상 규칙:
- 🔴 빨강: 매수목표가 ±1% 이내
- 🟠 주황: 매수목표가 ±3% 이내
- 🟡 노랑: 매수목표가 ±5% 이내
- ⚪ 회색: 그 외

필터:
- 상태별 (관찰중 / 타점근접 / 매수완료 등)
- 패턴 타입별

### 5.3 종목 상세 페이지 📈
**페이지: `3_종목_상세.py`**

섹션 구성:
1. **종목 정보 헤더**: 종목명, 현재가, 등락률, 관찰일수
2. **가격 차트** (Plotly 캔들차트)
   - 일봉 (최근 6개월 기본)
   - 이평선 20/60/120일
   - **수평선 오버레이**: 매수목표가(녹색), 손절가(빨강), 1차목표가(파랑), 2차목표가(하늘)
3. **R:R 및 수익률 시뮬레이션**
   - 현재가 기준 가정 매수 시 손실률, 1차 목표 수익률
4. **관찰 로그 타임라인** (observation_log 역순)
5. **매수 근거 (thesis)** 표시 + 수정 가능

### 5.4 일일 스냅샷 배치 🕕
**스크립트: `scripts/daily_snapshot.py`**

실행 시점: 장 마감 후 18:00 (Windows 작업 스케줄러)

로직:
1. watchlist에서 모든 관심종목 조회
2. pykrx `stock.get_market_ohlcv_by_date`로 당일 OHLCV 수집
   - 종목당 0.3초 sleep (rate limit)
3. price_history 테이블에 upsert
4. 각 종목별 근접도 계산 → 조건 충족 시 알림 큐에 추가
5. `check_alerts.py` 호출 → 텔레그램 발송

로그: `logs/daily_snapshot_YYYYMMDD.log`

### 5.5 텔레그램 알림 📱
**모듈: `src/notifier.py`**

알림 트리거:
- 매수 타점 ±5% 최초 진입
- 매수 타점 ±3% 진입 (더 강한 알림)
- 매수 타점 터치 (±1%)
- 손절가 하회 (status='매수완료'인 종목만)

메시지 포맷:
```
🎯 타점 근접 알림
━━━━━━━━━━━━━
📌 종목: 산일전기 (062040)
💰 현재가: 58,300원 (+2.1%)
🎯 매수목표: 57,500원
📊 근접도: +1.39%
⚖️ R:R: 1:3.5
📝 근거: 60일 이평선 2차 테스트 + VCP 3차 수축
━━━━━━━━━━━━━
관찰 45일차
```

중복 방지:
- 같은 종목 같은 알림 타입은 **24시간 내 1회만** 발송

### 5.6 관찰 히스토리 📜
**페이지: `4_관찰_히스토리.py`**

전체 관찰 이벤트 타임라인:
- 날짜별 그룹핑
- 종목별 필터링
- 이벤트 타입별 필터링

통계 대시보드:
- 지금까지 관찰한 총 종목 수
- 평균 관찰 기간
- 타점 터치 후 매수 전환율
- 패턴 타입별 성공률 (status='매수완료' 기준)

### 5.7 Excel 내보내기 📑
**모듈: `src/exporter.py`**

기능:
- 전체 watchlist 스냅샷 → `exports/watchlist_YYYYMMDD.xlsx`
- 시트 구성:
  - `관심종목` (전체 리스트)
  - `타점근접` (±5% 이내)
  - `가격이력` (price_history, 최근 30일)
- 기존 매매일지(올원스톡-원본모음.xlsx)의 컬럼명과 호환되도록 포맷

---

## 6. 구현 Phase (우선순위)

### Phase 1: 기초 인프라 (0.5일)
- [ ] 프로젝트 구조 생성
- [ ] `requirements.txt` 작성
- [ ] `database.py`: SQLite 스키마 생성 함수
- [ ] `data_collector.py`: pykrx 래퍼 (종목명, 종가 조회)
- [ ] `.env.example`, `.gitignore`, `README.md`

### Phase 2: 관심종목 CRUD (1일)
- [ ] `watchlist.py`: CRUD 로직
- [ ] `analyzer.py`: R:R 계산, 근접도 계산
- [ ] Streamlit 페이지: `1_관심종목_관리.py`
- [ ] **R:R 1:3 게이트** 구현
- [ ] 단위 테스트 (pytest)

### Phase 3: 일일 스냅샷 (0.5일)
- [ ] `scripts/daily_snapshot.py`
- [ ] `price_history` 저장 로직
- [ ] `run_snapshot.bat` (Windows 배치파일)

### Phase 4: 대시보드 시각화 (1일)
- [ ] `app/main.py` Streamlit 홈
- [ ] `2_대시보드.py`: 정렬 + 근접도 색상
- [ ] `3_종목_상세.py`: Plotly 캔들차트 + 수평선
- [ ] `run_dashboard.bat`

### Phase 5: 텔레그램 알림 (0.5일)
- [ ] `notifier.py`: 텔레그램 봇 클라이언트
- [ ] 중복 방지 로직
- [ ] `check_alerts.py`: 스냅샷과 연동

### Phase 6: 히스토리 & 내보내기 (0.5일)
- [ ] `4_관찰_히스토리.py`
- [ ] `exporter.py`: Excel 내보내기
- [ ] `5_설정.py`: 알림 임계치, 텔레그램 토큰 UI

**총 예상: 4일**

---

## 7. requirements.txt

```txt
pykrx>=1.0.45
streamlit>=1.30.0
pandas>=2.0.0
plotly>=5.17.0
python-telegram-bot>=20.7
openpyxl>=3.1.2
pyyaml>=6.0
python-dotenv>=1.0.0
pytest>=7.4.0
```

---

## 8. Windows 실행 가이드

### 8.1 최초 셋업
```cmd
cd wonyotti-stalker
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
:: .env 파일 수정 (텔레그램 토큰 입력)
python -m src.database
```

### 8.2 일상 사용
- **대시보드 실행**: `scripts\run_dashboard.bat` 더블클릭
- **일일 스냅샷 (수동)**: `scripts\run_snapshot.bat` 더블클릭
- **일일 스냅샷 (자동)**: Windows 작업 스케줄러 → 매일 18:00 `run_snapshot.bat` 실행 등록

### 8.3 텔레그램 봇 준비
1. Telegram에서 `@BotFather` 검색
2. `/newbot` → 봇 이름 입력 → API 토큰 발급
3. 본인 챗으로 `/start` 한 번 전송 → chat_id 확인
4. `.env`에 `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` 기입

---

## 9. 주요 함수 시그니처 (힌트)

```python
# src/analyzer.py
def calculate_rr_ratio(buy_target: float, stop_loss: float, target_1: float) -> float:
    """R:R 비율 계산. 반드시 소수점 2자리."""

def calculate_proximity(current_price: float, buy_target: float) -> float:
    """(current - buy_target) / buy_target * 100"""

def classify_proximity_level(proximity_pct: float) -> str:
    """'RED' (<=1%), 'ORANGE' (<=3%), 'YELLOW' (<=5%), 'GRAY' (else)"""

# src/data_collector.py
def get_stock_name(ticker: str) -> str:
    """pykrx로 종목명 조회"""

def get_latest_close(ticker: str) -> tuple[float, str]:
    """(종가, 날짜) 반환"""

def get_ohlcv(ticker: str, start: str, end: str) -> pd.DataFrame:
    """OHLCV DataFrame"""

# src/notifier.py
async def send_alert(chat_id: str, alert_type: str, stock_info: dict) -> bool:
    """텔레그램 알림 발송"""
```

---

## 10. 주의사항 및 함정

1. **pykrx 당일 종가 딜레이**: 장 마감(15:30) 후 약 20~30분 뒤부터 조회 가능. 스냅샷 배치는 **18:00 이후** 권장.
2. **pykrx rate limit**: 짧은 시간에 대량 호출 시 차단. 종목당 0.3초 sleep 필수.
3. **Streamlit 멀티페이지**: 파일명 앞 숫자(`1_`, `2_`)가 사이드바 순서를 결정. 한글 파일명 OK.
4. **SQLite 동시 쓰기**: Streamlit + 배치 스크립트 동시 실행 시 경합 주의. `journal_mode=WAL` 설정 권장.
5. **Windows 작업 스케줄러**: 가상환경 activate를 `.bat`에 반드시 포함할 것.
6. **텔레그램 봇 폴링 불필요**: 이 프로젝트는 **발송만 하는 단방향**이므로 webhook/polling 없음. 토큰 + chat_id만 있으면 끝.
7. **상태 전환 자동화**: 현재가가 매수목표가 ±3% 진입 시 `status`를 자동으로 '타점근접'으로 변경. 사용자가 매수 완료 체크하면 '매수완료'.

---

## 11. 확장 여지 (Phase 2+ 이후)

현재는 구현하지 않되, 구조 설계 시 고려:
- 피라미딩 계산기 (1차/2차 추가매수 시점, 평균단가 추적)
- VCP 자동 감지 알고리즘 (변동성 수축 패턴 인식)
- 52주 신고가 돌파 알림 (CAN SLIM의 N)
- 거래량 이상 급증 알림 (CAN SLIM의 V)
- 기존 매매일지(올원스톡-원본모음.xlsx)와 실시간 양방향 동기화

---

## 12. 빌드 시작 지시사항

Claude Code는 이 문서를 읽고 **Phase 1부터 순차적으로** 구현한다.
각 Phase 완료 시 사용자에게 확인받고 다음 Phase로 진행한다.
불확실한 설계 결정은 **"한국 주식 실전 투자자의 관점에서 보수적으로"** 판단한다.
