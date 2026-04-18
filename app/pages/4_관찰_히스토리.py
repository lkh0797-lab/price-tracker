"""관찰 히스토리 — 전체 관찰 이벤트 타임라인 + 통계."""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402
from sqlalchemy import select  # noqa: E402

from src import database  # noqa: E402
from src.models import Alert, ObservationLog, Watchlist  # noqa: E402

st.set_page_config(page_title="관찰 히스토리", page_icon="📜", layout="wide")
st.title("📜 관찰 히스토리")
st.caption("모든 관찰 이벤트와 알림을 한 곳에서 확인합니다.")


# ──────────────────────────────────────────────────────────
# 데이터 로드
# ──────────────────────────────────────────────────────────
def _load() -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """events_df, alerts_df, stats 반환."""
    with database.session_scope() as s:
        wls = list(s.execute(select(Watchlist)).scalars())
        id_to_wl = {wl.id: wl for wl in wls}

        # observation_log
        logs = list(
            s.execute(
                select(ObservationLog).order_by(ObservationLog.date.desc())
            ).scalars()
        )
        events = []
        for lg in logs:
            wl = id_to_wl.get(lg.watchlist_id)
            events.append(
                {
                    "날짜": lg.date,
                    "종목": (wl.name if wl else f"#{lg.watchlist_id}"),
                    "티커": (wl.ticker if wl else ""),
                    "이벤트": lg.event_type or "",
                    "가격": lg.price,
                    "메모": lg.note or "",
                }
            )
        events_df = pd.DataFrame(events)

        # alerts
        alerts = list(
            s.execute(select(Alert).order_by(Alert.sent_at.desc())).scalars()
        )
        alert_rows = []
        for a in alerts:
            wl = id_to_wl.get(a.watchlist_id)
            alert_rows.append(
                {
                    "시각": a.sent_at,
                    "종목": (wl.name if wl else f"#{a.watchlist_id}"),
                    "티커": (wl.ticker if wl else ""),
                    "타입": a.alert_type or "",
                    "상태": a.delivery_status or "",
                    "메시지": (a.message or "")[:80],
                }
            )
        alerts_df = pd.DataFrame(alert_rows)

        # 통계
        today = date.today()
        obs_days_list = [(today - wl.observation_start).days for wl in wls]
        avg_obs = (sum(obs_days_list) / len(obs_days_list)) if obs_days_list else 0
        bought_cnt = sum(1 for wl in wls if wl.status == "매수완료")

        # 패턴별 매수전환율
        pattern_stats: dict[str, dict] = {}
        for wl in wls:
            key = wl.pattern_type or "(미지정)"
            d = pattern_stats.setdefault(key, {"total": 0, "bought": 0})
            d["total"] += 1
            if wl.status == "매수완료":
                d["bought"] += 1

        stats = {
            "총_종목수": len(wls),
            "평균_관찰일": round(avg_obs, 1),
            "매수완료_수": bought_cnt,
            "매수전환율": (
                round(bought_cnt / len(wls) * 100, 1) if wls else 0.0
            ),
            "패턴별": pattern_stats,
        }
        return events_df, alerts_df, stats


events_df, alerts_df, stats = _load()


# ──────────────────────────────────────────────────────────
# 통계
# ──────────────────────────────────────────────────────────
c1, c2, c3, c4 = st.columns(4)
c1.metric("총 종목", stats["총_종목수"])
c2.metric("평균 관찰일", f"{stats['평균_관찰일']}일")
c3.metric("매수완료", stats["매수완료_수"])
c4.metric("매수 전환율", f"{stats['매수전환율']}%")

with st.expander("📊 패턴별 전환율"):
    if stats["패턴별"]:
        rows = []
        for pat, d in stats["패턴별"].items():
            ratio = (d["bought"] / d["total"] * 100) if d["total"] else 0.0
            rows.append(
                {
                    "패턴": pat,
                    "전체": d["total"],
                    "매수완료": d["bought"],
                    "전환율(%)": round(ratio, 1),
                }
            )
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
    else:
        st.info("등록된 종목이 없습니다.")


st.divider()

# ──────────────────────────────────────────────────────────
# 이벤트 타임라인
# ──────────────────────────────────────────────────────────
st.subheader("🗓️ 관찰 이벤트 타임라인")

if events_df.empty:
    st.info("기록된 관찰 이벤트가 없습니다. 스냅샷 배치가 돌면 자동전환 로그가 쌓입니다.")
else:
    # 필터
    f1, f2 = st.columns(2)
    stocks = ["전체"] + sorted(events_df["종목"].unique().tolist())
    event_types = ["전체"] + sorted(
        [e for e in events_df["이벤트"].unique() if e]
    )
    sel_stock = f1.selectbox("종목", stocks)
    sel_event = f2.selectbox("이벤트 타입", event_types)

    view = events_df.copy()
    if sel_stock != "전체":
        view = view[view["종목"] == sel_stock]
    if sel_event != "전체":
        view = view[view["이벤트"] == sel_event]

    st.caption(f"{len(view)}건")
    st.dataframe(view, use_container_width=True, hide_index=True)

st.divider()

# ──────────────────────────────────────────────────────────
# 알림 로그
# ──────────────────────────────────────────────────────────
st.subheader("🔔 알림 발송 이력")

if alerts_df.empty:
    st.info("아직 발송된 알림이 없습니다.")
else:
    st.caption(f"{len(alerts_df)}건")
    st.dataframe(alerts_df, use_container_width=True, hide_index=True)
