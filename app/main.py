"""Streamlit 홈. 환영 + 핵심 KPI + 페이지 안내."""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import streamlit as st  # noqa: E402
from sqlalchemy import func, select  # noqa: E402

from src import database, watchlist  # noqa: E402
from src.models import Alert  # noqa: E402

st.set_page_config(
    page_title="Price Tracker",
    page_icon="🎯",
    layout="wide",
)

database.init_db()

st.title("🎯 Price Tracker")
st.caption("좋은 종목을 발굴해도 타점 오기 전에 잊어버린다 — 이걸 막는 툴")

# ── KPI 수집 ─────────────────────────────────────────────
with database.session_scope() as s:
    rows = watchlist.list_watchlist(s)
    total = len(rows)
    near_cnt = sum(1 for r in rows if r.status == "타점근접")
    obs_days_list = [(date.today() - r.observation_start).days for r in rows]

    # 오늘 발송된 알림 수
    today_alerts = s.execute(
        select(func.count()).select_from(Alert).where(
            func.date(Alert.sent_at) == date.today()
        )
    ).scalar() or 0

avg_obs = (sum(obs_days_list) / len(obs_days_list)) if obs_days_list else 0.0

c1, c2, c3, c4 = st.columns(4)
c1.metric("전체 관심종목", total)
c2.metric("타점근접", near_cnt)
c3.metric("평균 관찰기간", f"{avg_obs:.1f}일")
c4.metric("오늘 알림 수", today_alerts)

st.divider()

st.info("👈 왼쪽 사이드바에서 페이지를 선택하세요.")

st.markdown(
    """
    ### 🚧 구현 진척도
    - ✅ **관심종목 관리** — 등록/편집/삭제 + R:R 1:3 게이트
    - ✅ **일일 스냅샷 배치** — 장 마감 후 실행 → price_history + 자동전환
    - ✅ **대시보드 / 종목 상세**
    - ✅ **텔레그램 알림** — 타점 근접 시 자동 발송
    - ✅ **히스토리 / 내보내기 / 설정**
    """
)
