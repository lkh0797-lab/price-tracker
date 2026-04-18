"""종목 상세 — Plotly 캔들 + 이평선 + 매수/손절/목표 수평선 + R:R 시뮬 + 관찰로그."""
from __future__ import annotations

import sys
from datetime import date, datetime, timedelta
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import pandas as pd  # noqa: E402
import plotly.graph_objects as go  # noqa: E402
import streamlit as st  # noqa: E402
from sqlalchemy import select  # noqa: E402

from src import (  # noqa: E402
    analyzer,
    config,
    data_collector,
    database,
    snapshot,
    watchlist,
)
from src.models import ObservationLog  # noqa: E402
from src.watchlist import ValidationError  # noqa: E402

st.set_page_config(page_title="종목 상세", page_icon="📈", layout="wide")
st.title("📈 종목 상세")

database.init_db()

LOOKBACK_DAYS = int(config.get("chart.default_lookback_days", 180))
MAS = list(config.get("chart.moving_averages", [20, 60, 120]) or [20, 60, 120])


# ── 종목 선택 ────────────────────────────────────────────
with database.session_scope() as s:
    wls = watchlist.list_watchlist(s)
    wl_snapshot = [
        {
            "id": r.id,
            "ticker": r.ticker,
            "name": r.name,
            "observation_start": r.observation_start,
            "buy_target": r.buy_target,
            "stop_loss": r.stop_loss,
            "target_1": r.target_1,
            "target_2": r.target_2,
            "rr_ratio": r.rr_ratio,
            "thesis": r.thesis,
            "pattern_type": r.pattern_type,
            "status": r.status,
        }
        for r in wls
    ]

if not wl_snapshot:
    st.info("등록된 종목이 없습니다. 📝 관심종목 관리 페이지에서 등록해주세요.")
    st.stop()

options = {f"{w['name']} ({w['ticker']})": w for w in wl_snapshot}
label = st.selectbox("종목 선택", list(options.keys()))
wl = options[label]


# ── 최근 가격 (DB) ──────────────────────────────────────
with database.session_scope() as s:
    recent = snapshot.get_recent_prices(s, wl["ticker"], limit=2)
    obs_logs = list(
        s.execute(
            select(ObservationLog)
            .where(ObservationLog.watchlist_id == wl["id"])
            .order_by(ObservationLog.date.desc(), ObservationLog.id.desc())
        ).scalars()
    )
    obs_log_snap = [
        {"date": o.date, "event_type": o.event_type, "price": o.price, "note": o.note}
        for o in obs_logs
    ]

current_price = recent[0].close if recent else None
prev_price = recent[1].close if len(recent) >= 2 else None
latest_date = recent[0].date if recent else None
change_pct = (
    ((current_price - prev_price) / prev_price * 100)
    if current_price is not None and prev_price
    else None
)
obs_days = (date.today() - wl["observation_start"]).days


# ── 헤더 ────────────────────────────────────────────────
st.subheader(f"{wl['name']} ({wl['ticker']})")

h1, h2, h3, h4 = st.columns(4)
h1.metric(
    "현재가",
    f"{current_price:,.0f}원" if current_price else "—",
    delta=f"{change_pct:+.2f}%" if change_pct is not None else None,
)
h2.metric("매수목표가", f"{wl['buy_target']:,.0f}원")
prox_str = "—"
if current_price is not None:
    prox = analyzer.calculate_proximity(current_price, wl["buy_target"])
    prox_str = f"{prox:+.2f}%"
h3.metric("근접도", prox_str)
h4.metric("관찰일수", f"{obs_days}일")

status_caption = f"**상태:** {wl['status']}  ·  **패턴:** {wl['pattern_type'] or '-'}  ·  **R:R:** 1:{wl['rr_ratio']}"
if latest_date:
    status_caption += f"  ·  *가격 기준일: {latest_date}*"
else:
    status_caption += "  ·  *⚠️ price_history 없음 (스냅샷 배치 필요)*"
st.caption(status_caption)

st.divider()


# ── Plotly 캔들차트 ─────────────────────────────────────
st.subheader("📉 가격 차트")


@st.cache_data(ttl=3600, show_spinner="가격 데이터 로딩 중...")
def fetch_ohlcv_cached(ticker: str, lookback_days: int) -> pd.DataFrame:
    end = datetime.now()
    start = end - timedelta(days=lookback_days + 30)  # 이평선 초반 채우기용 여유
    df = data_collector.get_ohlcv(
        ticker, start.strftime("%Y%m%d"), end.strftime("%Y%m%d")
    )
    return df


try:
    df = fetch_ohlcv_cached(wl["ticker"], LOOKBACK_DAYS)
except Exception as e:
    st.error(f"가격 데이터 조회 실패: {e}")
    df = pd.DataFrame()

if df.empty:
    st.warning("가격 데이터가 없습니다.")
else:
    fig = go.Figure()

    fig.add_trace(
        go.Candlestick(
            x=df.index,
            open=df["open"],
            high=df["high"],
            low=df["low"],
            close=df["close"],
            name="OHLC",
            increasing_line_color="#e74c3c",
            decreasing_line_color="#3498db",
        )
    )

    for window in MAS:
        ma = df["close"].rolling(window).mean()
        fig.add_trace(
            go.Scatter(
                x=df.index,
                y=ma,
                mode="lines",
                name=f"MA{window}",
                line=dict(width=1.2),
                opacity=0.8,
            )
        )

    # 수평선: 매수(녹), 손절(적), 1차(청), 2차(하늘)
    fig.add_hline(
        y=wl["buy_target"], line_color="green", line_dash="dash", line_width=2,
        annotation_text=f"매수 {wl['buy_target']:,.0f}",
        annotation_position="right", annotation_font_color="green",
    )
    fig.add_hline(
        y=wl["stop_loss"], line_color="red", line_dash="dash", line_width=2,
        annotation_text=f"손절 {wl['stop_loss']:,.0f}",
        annotation_position="right", annotation_font_color="red",
    )
    fig.add_hline(
        y=wl["target_1"], line_color="blue", line_dash="dash", line_width=2,
        annotation_text=f"1차 {wl['target_1']:,.0f}",
        annotation_position="right", annotation_font_color="blue",
    )
    if wl["target_2"]:
        fig.add_hline(
            y=wl["target_2"], line_color="skyblue", line_dash="dash", line_width=2,
            annotation_text=f"2차 {wl['target_2']:,.0f}",
            annotation_position="right", annotation_font_color="#3498db",
        )

    # 최근 LOOKBACK_DAYS 만 화면에 표시 (이평선은 여유분으로 이미 계산됨)
    visible_start = df.index[-1] - timedelta(days=LOOKBACK_DAYS)
    fig.update_layout(
        xaxis=dict(
            rangeslider=dict(visible=False),
            range=[visible_start, df.index[-1]],
        ),
        height=600,
        margin=dict(l=20, r=120, t=30, b=20),
        hovermode="x unified",
        legend=dict(orientation="h", yanchor="bottom", y=1.02),
    )

    st.plotly_chart(fig, use_container_width=True)

st.divider()


# ── R:R / 수익률 시뮬레이션 ─────────────────────────────
st.subheader("⚖️ R:R & 수익률 시뮬레이션")

s1, s2, s3 = st.columns(3)
s1.metric("R:R", f"1:{wl['rr_ratio']}")

if current_price is not None:
    risk_pct = (wl["stop_loss"] - current_price) / current_price * 100
    reward_pct = (wl["target_1"] - current_price) / current_price * 100
    s2.metric("현재가 기준 손실률 (손절까지)", f"{risk_pct:+.2f}%")
    s3.metric("현재가 기준 수익률 (1차목표까지)", f"{reward_pct:+.2f}%")
else:
    s2.metric("손실률", "—")
    s3.metric("수익률", "—")

st.caption(
    "※ 시뮬레이션은 *현재가에 지금 매수한다면* 가정이며, "
    f"원래 계획된 매수목표가({wl['buy_target']:,.0f})와 다를 수 있습니다."
)

st.divider()


# ── 관찰 로그 타임라인 ──────────────────────────────────
st.subheader("📜 관찰 로그")

if not obs_log_snap:
    st.info("기록된 이벤트가 없습니다.")
else:
    log_df = pd.DataFrame(
        [
            {
                "날짜": o["date"],
                "이벤트": o["event_type"] or "-",
                "가격": f"{o['price']:,.0f}" if o["price"] else "-",
                "메모": o["note"] or "",
            }
            for o in obs_log_snap
        ]
    )
    st.dataframe(log_df, use_container_width=True, hide_index=True)

st.divider()


# ── 매수 근거 (thesis) 수정 ─────────────────────────────
st.subheader("📝 매수 근거 (thesis)")

with st.form("thesis_form"):
    new_thesis = st.text_area(
        "매수 근거",
        value=wl["thesis"],
        height=120,
        help=f"최소 {config.get('watchlist.thesis_min_length', 20)}자 필요",
    )
    save = st.form_submit_button("💾 저장", type="primary")
    if save:
        try:
            with database.session_scope() as s:
                watchlist.update_watchlist(s, wl["id"], {"thesis": new_thesis})
            st.success("✅ 저장되었습니다.")
            st.rerun()
        except ValidationError as e:
            st.error(f"저장 실패: {e}")
