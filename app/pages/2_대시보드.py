"""대시보드 페이지 — 근접도 정렬 + 색상 표시 + 필터."""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402
from sqlalchemy import func, select  # noqa: E402

from src import analyzer, config, database, snapshot, watchlist  # noqa: E402
from src.models import Alert  # noqa: E402

st.set_page_config(page_title="대시보드", page_icon="📊", layout="wide")
st.title("📊 대시보드")

database.init_db()

# config 로드
RED = float(config.get("proximity.red_pct", 1.0))
ORANGE = float(config.get("proximity.orange_pct", 3.0))
YELLOW = float(config.get("proximity.yellow_pct", 5.0))
STATUSES = list(config.get("watchlist.statuses", []) or [])
PATTERNS = list(config.get("watchlist.patterns", []) or [])


# ── 데이터 수집 ──────────────────────────────────────────
def load_dashboard_rows() -> list[dict]:
    """watchlist + 최신 price_history 를 조인해 한 번에 구성."""
    data: list[dict] = []
    with database.session_scope() as s:
        wls = watchlist.list_watchlist(s)
        for wl in wls:
            latest = snapshot.get_latest_price(s, wl.ticker)
            current = latest.close if latest else None
            latest_date = latest.date if latest else None

            if current is not None:
                prox = analyzer.calculate_proximity(current, wl.buy_target)
                level = analyzer.classify_proximity_level(prox)
            else:
                prox = None
                level = None

            data.append(
                {
                    "id": wl.id,
                    "종목코드": wl.ticker,
                    "종목명": wl.name,
                    "현재가": current,
                    "가격일자": latest_date,
                    "매수목표가": wl.buy_target,
                    "손절가": wl.stop_loss,
                    "1차목표": wl.target_1,
                    "근접도(%)": prox,
                    "_level": level,
                    "R:R": wl.rr_ratio,
                    "관찰일수": (date.today() - wl.observation_start).days,
                    "패턴": wl.pattern_type or "-",
                    "상태": wl.status,
                }
            )
    return data


rows = load_dashboard_rows()


# ── KPI ─────────────────────────────────────────────────
total = len(rows)
near_cnt = sum(1 for r in rows if r["상태"] == "타점근접")
within_3pct = sum(
    1 for r in rows if r["근접도(%)"] is not None and abs(r["근접도(%)"]) <= 3
)
avg_obs = (sum(r["관찰일수"] for r in rows) / total) if total else 0.0

with database.session_scope() as s:
    today_alerts = s.execute(
        select(func.count())
        .select_from(Alert)
        .where(func.date(Alert.sent_at) == date.today())
    ).scalar() or 0

c1, c2, c3, c4 = st.columns(4)
c1.metric("전체 관심종목", total)
c2.metric("타점 근접 (±3%)", within_3pct)
c3.metric("평균 관찰기간", f"{avg_obs:.1f}일")
c4.metric("오늘 알림", today_alerts)

st.divider()


# ── 필터 ────────────────────────────────────────────────
if not rows:
    st.info("등록된 종목이 없습니다. 📝 관심종목 관리 페이지에서 등록해주세요.")
    st.stop()

f1, f2 = st.columns(2)
status_pick = f1.multiselect(
    "상태 필터",
    options=STATUSES,
    default=STATUSES,
)
pattern_opts = sorted({r["패턴"] for r in rows})
pattern_pick = f2.multiselect(
    "패턴 필터",
    options=pattern_opts,
    default=pattern_opts,
)

filtered = [
    r for r in rows
    if r["상태"] in status_pick and r["패턴"] in pattern_pick
]


# ── 테이블 ──────────────────────────────────────────────
def _proximity_style(val):
    """근접도 절대값 기반 배경색 — analyzer 기준과 동기화."""
    if val is None or pd.isna(val):
        return ""
    a = abs(val)
    if a <= RED:
        return "background-color: #ff4d4d; color: white; font-weight: bold;"
    if a <= ORANGE:
        return "background-color: #ff9933; color: white;"
    if a <= YELLOW:
        return "background-color: #ffd633;"
    return "background-color: #e8e8e8;"


if not filtered:
    st.warning("필터 조건에 해당하는 종목이 없습니다.")
else:
    # 근접도 절대값 오름차순 (타점 가까운 순). None 은 맨 뒤로.
    filtered.sort(key=lambda r: (r["근접도(%)"] is None, abs(r["근접도(%)"] or 9999)))

    df = pd.DataFrame(
        [
            {
                "종목명": r["종목명"],
                "종목코드": r["종목코드"],
                "현재가": r["현재가"],
                "매수목표가": r["매수목표가"],
                "근접도(%)": r["근접도(%)"],
                "R:R": r["R:R"],
                "관찰일수": r["관찰일수"],
                "패턴": r["패턴"],
                "상태": r["상태"],
                "가격일자": r["가격일자"],
            }
            for r in filtered
        ]
    )

    styler = df.style.map(_proximity_style, subset=["근접도(%)"]).format(
        {
            "현재가": lambda v: f"{v:,.0f}" if v is not None and pd.notna(v) else "—",
            "매수목표가": "{:,.0f}",
            "근접도(%)": lambda v: f"{v:+.2f}" if v is not None and pd.notna(v) else "—",
            "R:R": lambda v: f"1:{v}" if v is not None and pd.notna(v) else "—",
        }
    )

    st.dataframe(styler, use_container_width=True, hide_index=True)

    st.caption(
        f"🔴 ±{RED:.0f}% 이내 · 🟠 ±{ORANGE:.0f}% 이내 · 🟡 ±{YELLOW:.0f}% 이내 · ⚪ 그 외  "
        f"— 행은 근접도 절대값 오름차순 (타점 가까운 순) 정렬됨"
    )

    missing = [r for r in filtered if r["현재가"] is None]
    if missing:
        tickers = ", ".join(f"{r['종목명']}({r['종목코드']})" for r in missing)
        st.warning(
            f"⚠️ 다음 종목은 가격 데이터가 없습니다: {tickers}\n\n"
            "→ `python -m scripts.daily_snapshot` 으로 스냅샷을 먼저 실행해주세요."
        )
