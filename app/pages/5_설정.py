"""설정 — 현재 운영 값 확인, 텔레그램 상태, 수동 작업 (스냅샷/알림/Excel 내보내기).

⚠️ config.yaml 은 여기서 직접 수정하지 않습니다.
값 변경은 `config/config.yaml` 을 직접 편집한 뒤 페이지 새로고침 하세요.
(이 방침은 "설정값은 yaml 한 곳"이라는 프로젝트 원칙에서 옵니다.)
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import streamlit as st  # noqa: E402

from src import config, database, exporter, notifier  # noqa: E402

st.set_page_config(page_title="설정", page_icon="⚙️", layout="wide")
st.title("⚙️ 설정 · 운영 도구")


# ──────────────────────────────────────────────────────────
# 1. 텔레그램 상태
# ──────────────────────────────────────────────────────────
st.header("🔔 텔레그램 알림")

token, chat_id = notifier.get_telegram_credentials()
configured = notifier.is_configured()

cc1, cc2 = st.columns(2)
cc1.markdown(
    f"**봇 토큰**: {'✅ 설정됨' if token else '❌ 미설정'}"
)
cc2.markdown(
    f"**Chat ID**: {'✅ 설정됨' if chat_id else '❌ 미설정'}"
)

if not configured:
    st.warning(
        "`.env` 파일에 아래 두 값을 입력한 뒤 서버를 재시작하세요.\n\n"
        "```\nTELEGRAM_BOT_TOKEN=...\nTELEGRAM_CHAT_ID=...\n```"
    )
else:
    if st.button("🧪 테스트 메시지 발송", type="primary"):
        ok = notifier.send_telegram(
            token, chat_id, "✅ Price Tracker 테스트 메시지"
        )
        if ok:
            st.success("발송 성공 — 텔레그램에서 확인하세요.")
        else:
            st.error("발송 실패. 토큰/Chat ID 와 네트워크를 확인하세요.")


st.divider()

# ──────────────────────────────────────────────────────────
# 2. 현재 config (읽기 전용)
# ──────────────────────────────────────────────────────────
st.header("📋 현재 config.yaml")
st.caption(
    "이 값은 `config/config.yaml` 에서 관리합니다. 여기서는 확인만 가능합니다."
)

with st.expander("근접도 · 자동전환", expanded=True):
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("RED 임계", f"±{config.get('proximity.red_pct')}%")
    c2.metric("ORANGE 임계", f"±{config.get('proximity.orange_pct')}%")
    c3.metric("YELLOW 임계", f"±{config.get('proximity.yellow_pct')}%")
    c4.metric("자동전환 임계", f"±{config.get('proximity.auto_transition_pct')}%")

with st.expander("알림 트리거 · 쿨다운", expanded=True):
    st.metric("쿨다운(시간)", config.get("alerts.cooldown_hours"))
    triggers = config.get("alerts.triggers", []) or []
    if triggers:
        st.table(
            [{"타입": t.get("type"), "임계(%)": t.get("threshold_pct")} for t in triggers]
        )

with st.expander("관심종목 게이트"):
    c1, c2 = st.columns(2)
    c1.metric("최소 R:R", f"1:{config.get('watchlist.rr_ratio_min')}")
    c2.metric("근거 최소 글자수", config.get("watchlist.thesis_min_length"))

with st.expander("차트 · 데이터"):
    c1, c2, c3 = st.columns(3)
    c1.metric("차트 lookback(일)", config.get("chart.default_lookback_days"))
    c2.metric("이평선", str(config.get("chart.moving_averages")))
    c3.metric(
        "pykrx rate-limit(초)", config.get("data.pykrx_rate_limit_sec")
    )


st.divider()

# ──────────────────────────────────────────────────────────
# 3. 수동 작업
# ──────────────────────────────────────────────────────────
st.header("🛠️ 수동 작업")

col_snap, col_alert, col_excel = st.columns(3)

with col_snap:
    st.subheader("📸 스냅샷 실행")
    st.caption("장 마감(18:00) 이후 권장. pykrx 호출량에 따라 수 분 걸릴 수 있음.")
    if st.button("일일 스냅샷 실행", key="run_snapshot"):
        from scripts import daily_snapshot

        with st.spinner("스냅샷 + 알림 체크 중..."):
            try:
                result = daily_snapshot.run()
                st.success(
                    f"완료 — total={result['total']}, "
                    f"success={result['success']}, "
                    f"failed={result['failed']}, "
                    f"transitions={result['transitions']}"
                )
                if "alerts" in result:
                    st.json(result["alerts"])
            except Exception as e:
                st.error(f"실패: {e}")

with col_alert:
    st.subheader("🔔 알림 체크만")
    st.caption("스냅샷 없이 현재 DB 가격 기준으로 알림만 재평가.")
    if st.button("알림 체크 실행", key="run_alerts"):
        from scripts import check_alerts

        with st.spinner("알림 체크 중..."):
            try:
                result = check_alerts.run()
                st.success("완료")
                st.json(result)
            except Exception as e:
                st.error(f"실패: {e}")

with col_excel:
    st.subheader("📑 Excel 내보내기")
    st.caption("watchlist + 타점근접 + 최근 가격이력을 단일 xlsx 로.")
    if st.button("Excel 생성", key="run_excel"):
        with st.spinner("파일 생성 중..."):
            try:
                with database.session_scope() as s:
                    out = exporter.export_watchlist_snapshot(s)
                st.success(f"생성 완료: `{out}`")
                try:
                    with open(out, "rb") as f:
                        st.download_button(
                            "⬇️ 다운로드",
                            data=f.read(),
                            file_name=out.name,
                            mime=(
                                "application/vnd.openxmlformats-"
                                "officedocument.spreadsheetml.sheet"
                            ),
                        )
                except Exception:
                    pass
            except Exception as e:
                st.error(f"실패: {e}")


st.divider()

# ──────────────────────────────────────────────────────────
# 4. 환경 정보
# ──────────────────────────────────────────────────────────
st.header("🖥️ 환경 정보")
env_info = {
    "DATABASE_URL": os.getenv("DATABASE_URL", "(default: sqlite:///data/stalker.db)"),
    "프로젝트 루트": str(_ROOT),
    "config 경로": str(_ROOT / "config" / "config.yaml"),
    "exports 폴더": str(_ROOT / config.get("export.folder", "exports")),
}
st.json(env_info)
