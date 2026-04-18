"""관심종목 등록 / 편집 / 삭제 페이지.

- 종목코드 입력 → pykrx 로 종목명 자동 조회
- 실시간 R:R 프리뷰
- R:R < config.watchlist.rr_ratio_min 이면 확인 체크박스 강제
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

# 프로젝트 루트 sys.path 주입
_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from src import config, data_collector, database, watchlist  # noqa: E402
from src.watchlist import ValidationError  # noqa: E402

st.set_page_config(page_title="관심종목 관리", page_icon="📝", layout="wide")
st.title("📝 관심종목 관리")

database.init_db()

RR_MIN = float(config.get("watchlist.rr_ratio_min", 3.0))
THESIS_MIN = int(config.get("watchlist.thesis_min_length", 20))
STATUSES = list(config.get("watchlist.statuses", []) or ["관찰중"])
PATTERNS = list(config.get("watchlist.patterns", []) or ["기타"])
DEFAULT_STATUS = config.get("watchlist.default_status", "관찰중")

tab_new, tab_list = st.tabs(["➕ 새 종목 등록", "📋 등록 종목 목록"])


# ──────────────────────────────────────────────────────────
# 새 종목 등록
# ──────────────────────────────────────────────────────────
with tab_new:
    st.subheader("1단계: 종목코드 입력 후 종목명 조회")

    col_a, col_b = st.columns([1, 2])
    ticker_input = col_a.text_input(
        "종목코드 (6자리)", max_chars=6, placeholder="예: 005930"
    )
    if col_b.button("🔍 종목명 조회", disabled=not ticker_input.strip(), use_container_width=True):
        try:
            name = data_collector.get_stock_name(ticker_input.strip())
            st.session_state["_resolved_ticker"] = ticker_input.strip()
            st.session_state["_resolved_name"] = name
            st.success(f"✅ `{ticker_input.strip()}` → **{name}**")
        except Exception as e:
            for k in ("_resolved_ticker", "_resolved_name"):
                st.session_state.pop(k, None)
            st.error(f"종목 조회 실패: {e}")

    resolved_ticker = st.session_state.get("_resolved_ticker", "")
    resolved_name = st.session_state.get("_resolved_name", "")

    st.divider()
    st.subheader("2단계: 매수 조건 입력")

    if not resolved_name:
        st.warning("⚠️ 먼저 종목명을 조회해야 등록할 수 있습니다.")

    with st.form("register_form", clear_on_submit=False):
        st.markdown(
            f"**종목:** {resolved_name or '(조회 전)'} "
            f"`{resolved_ticker or '------'}`"
        )

        c1, c2, c3 = st.columns(3)
        buy = c1.number_input("매수 목표가", min_value=0.0, step=100.0, format="%.2f")
        stop = c2.number_input("손절가", min_value=0.0, step=100.0, format="%.2f")
        t1 = c3.number_input("1차 목표가", min_value=0.0, step=100.0, format="%.2f")

        c4, c5 = st.columns(2)
        t2 = c4.number_input(
            "2차 목표가 (선택)", min_value=0.0, step=100.0, format="%.2f"
        )
        obs_start = c5.date_input("관찰 시작일", value=date.today())

        thesis = st.text_area(
            f"매수 근거 (최소 {THESIS_MIN}자)",
            placeholder="예) 60일 이평선 2차 테스트 + VCP 3차 수축 확인",
            height=100,
        )

        c6, c7 = st.columns(2)
        pattern = c6.selectbox("패턴 타입", PATTERNS)
        status = c7.selectbox(
            "상태",
            STATUSES,
            index=STATUSES.index(DEFAULT_STATUS) if DEFAULT_STATUS in STATUSES else 0,
        )

        # 실시간 R:R 프리뷰
        rr_preview = None
        if buy > stop > 0 and t1 > buy:
            rr_preview = round((t1 - buy) / (buy - stop), 2)
            if rr_preview >= RR_MIN:
                st.success(f"💡 R:R = **1:{rr_preview}** — 기준 1:{RR_MIN} 통과 ✅")
            else:
                st.error(
                    f"⚠️ R:R = **1:{rr_preview}** — 기준 1:{RR_MIN} 미달. "
                    "이 트레이드는 손익비 규칙에 어긋납니다."
                )

        force_low_rr = False
        if rr_preview is not None and rr_preview < RR_MIN:
            force_low_rr = st.checkbox(
                f"⚠️ R:R 1:{rr_preview}로 기준 미달임을 인지하고 그래도 등록합니다.",
                value=False,
            )

        submitted = st.form_submit_button(
            "등록", type="primary", use_container_width=True
        )

        if submitted:
            if not resolved_ticker or not resolved_name:
                st.error("❌ 먼저 종목명을 조회해주세요.")
            else:
                data = {
                    "ticker": resolved_ticker,
                    "name": resolved_name,
                    "buy_target": buy,
                    "stop_loss": stop,
                    "target_1": t1,
                    "target_2": (t2 if t2 > 0 else None),
                    "thesis": thesis,
                    "pattern_type": pattern,
                    "status": status,
                    "observation_start": obs_start,
                }
                try:
                    with database.session_scope() as s:
                        row = watchlist.create_watchlist(
                            s, data, allow_skip_rr_gate=force_low_rr
                        )
                        rr = row.rr_ratio
                        name = row.name
                        tk = row.ticker
                    st.success(f"✅ 등록 완료: {name} ({tk}) — R:R 1:{rr}")
                    for k in ("_resolved_ticker", "_resolved_name"):
                        st.session_state.pop(k, None)
                    st.rerun()
                except ValidationError as e:
                    st.error(f"❌ 등록 실패: {e}")


# ──────────────────────────────────────────────────────────
# 등록 종목 목록 + 편집/삭제
# ──────────────────────────────────────────────────────────
with tab_list:
    st.subheader("등록 종목")

    with database.session_scope() as s:
        rows = watchlist.list_watchlist(s)
        snapshot = [
            {
                "id": r.id,
                "ticker": r.ticker,
                "name": r.name,
                "buy_target": r.buy_target,
                "stop_loss": r.stop_loss,
                "target_1": r.target_1,
                "target_2": r.target_2,
                "rr_ratio": r.rr_ratio,
                "thesis": r.thesis,
                "pattern_type": r.pattern_type,
                "status": r.status,
                "observation_start": r.observation_start,
            }
            for r in rows
        ]

    if not snapshot:
        st.info("등록된 종목이 없습니다. ➕ 탭에서 등록해보세요.")
    else:
        df = pd.DataFrame(
            [
                {
                    "ID": r["id"],
                    "종목코드": r["ticker"],
                    "종목명": r["name"],
                    "매수목표가": r["buy_target"],
                    "손절가": r["stop_loss"],
                    "1차목표": r["target_1"],
                    "2차목표": r["target_2"],
                    "R:R": r["rr_ratio"],
                    "패턴": r["pattern_type"],
                    "상태": r["status"],
                    "관찰시작": r["observation_start"],
                }
                for r in snapshot
            ]
        )
        st.dataframe(df, use_container_width=True, hide_index=True)

        st.divider()
        st.subheader("편집 / 삭제")

        options = {
            f"{r['name']} ({r['ticker']}) — id={r['id']}": r for r in snapshot
        }
        label = st.selectbox("종목 선택", list(options.keys()))
        sel = options[label]

        with st.form("edit_form"):
            c1, c2, c3 = st.columns(3)
            e_buy = c1.number_input(
                "매수 목표가", value=float(sel["buy_target"]), step=100.0
            )
            e_stop = c2.number_input(
                "손절가", value=float(sel["stop_loss"]), step=100.0
            )
            e_t1 = c3.number_input(
                "1차 목표가", value=float(sel["target_1"]), step=100.0
            )

            e_t2 = st.number_input(
                "2차 목표가 (선택)",
                value=float(sel["target_2"] or 0),
                step=100.0,
            )
            e_thesis = st.text_area("매수 근거", value=sel["thesis"], height=80)

            c4, c5 = st.columns(2)
            e_status = c4.selectbox(
                "상태",
                STATUSES,
                index=STATUSES.index(sel["status"]) if sel["status"] in STATUSES else 0,
            )
            e_pattern = c5.selectbox(
                "패턴 타입",
                PATTERNS,
                index=PATTERNS.index(sel["pattern_type"])
                if sel["pattern_type"] in PATTERNS
                else 0,
            )

            # R:R 프리뷰
            if e_buy > e_stop > 0 and e_t1 > e_buy:
                preview_rr = round((e_t1 - e_buy) / (e_buy - e_stop), 2)
                if preview_rr < RR_MIN:
                    st.warning(f"⚠️ R:R 1:{preview_rr} — 기준 1:{RR_MIN} 미달")
                else:
                    st.info(f"R:R 1:{preview_rr}")

            e_force = st.checkbox(
                "R:R 기준 미달이어도 수정 진행", value=False
            )

            col_save, col_del = st.columns(2)
            save = col_save.form_submit_button(
                "💾 저장", type="primary", use_container_width=True
            )
            delete = col_del.form_submit_button(
                "🗑️ 삭제", use_container_width=True
            )

            if save:
                try:
                    with database.session_scope() as s:
                        watchlist.update_watchlist(
                            s,
                            sel["id"],
                            {
                                "buy_target": e_buy,
                                "stop_loss": e_stop,
                                "target_1": e_t1,
                                "target_2": e_t2 if e_t2 > 0 else None,
                                "thesis": e_thesis,
                                "status": e_status,
                                "pattern_type": e_pattern,
                            },
                            allow_skip_rr_gate=e_force,
                        )
                    st.success("✅ 저장됨")
                    st.rerun()
                except ValidationError as e:
                    st.error(f"❌ 저장 실패: {e}")

            if delete:
                try:
                    with database.session_scope() as s:
                        watchlist.delete_watchlist(s, sel["id"])
                    st.success("🗑️ 삭제됨")
                    st.rerun()
                except Exception as e:
                    st.error(f"삭제 실패: {e}")
