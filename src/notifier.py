"""텔레그램 알림 발송 + 중복 방지 + 메시지 포맷.

단방향 발송 전용 — polling/webhook 없음.
토큰은 env 에서, 임계치/쿨다운은 config.yaml 에서.
"""
from __future__ import annotations

import asyncio
import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Optional

from dotenv import load_dotenv
from sqlalchemy import select
from sqlalchemy.orm import Session

from src import config
from src.models import Alert

load_dotenv()

_LOGGER = logging.getLogger(__name__)

ALERT_HEADERS = {
    "터치": "🎯 매수 타점 터치!",
    "근접_3pct": "🔥 매수 타점 근접 (±3%)",
    "근접_5pct": "⚡ 매수 타점 근접 (±5%)",
    "손절터치": "🛑 손절가 하회!",
}


# ──────────────────────────────────────────────────────────
# 트리거 결정
# ──────────────────────────────────────────────────────────
def determine_alert_type(
    proximity_pct: float,
    status: str,
    current_price: float,
    stop_loss: float,
) -> Optional[str]:
    """발동 알림 타입 결정. 해당 없으면 None.

    우선순위:
    1. status=='매수완료' + current < stop_loss  → 손절터치
    2. 근접도 기준으로 가장 엄격한 트리거 (터치 → 3pct → 5pct)
    """
    if status == "매수완료" and current_price < stop_loss:
        return "손절터치"

    triggers = config.get("alerts.triggers", []) or []
    abs_p = abs(proximity_pct)

    # 손절터치 제외 + threshold 오름차순 (엄격한 것부터)
    cands = sorted(
        [t for t in triggers if t.get("type") != "손절터치"],
        key=lambda t: float(t.get("threshold_pct", 999)),
    )
    for t in cands:
        thr = float(t.get("threshold_pct", 999))
        if abs_p <= thr:
            return t.get("type")
    return None


# ──────────────────────────────────────────────────────────
# 메시지 포맷
# ──────────────────────────────────────────────────────────
def format_alert_message(alert_type: str, info: dict) -> str:
    header = ALERT_HEADERS.get(alert_type, "📢 알림")
    change_str = (
        f" ({info['change_pct']:+.2f}%)"
        if info.get("change_pct") is not None
        else ""
    )
    return (
        f"{header}\n"
        f"━━━━━━━━━━━━━\n"
        f"📌 종목: {info['name']} ({info['ticker']})\n"
        f"💰 현재가: {info['current_price']:,.0f}원{change_str}\n"
        f"🎯 매수목표: {info['buy_target']:,.0f}원\n"
        f"📊 근접도: {info['proximity_pct']:+.2f}%\n"
        f"⚖️ R:R: 1:{info['rr_ratio']}\n"
        f"📝 근거: {info['thesis']}\n"
        f"━━━━━━━━━━━━━\n"
        f"관찰 {info['obs_days']}일차"
    )


# ──────────────────────────────────────────────────────────
# 중복 방지 (쿨다운)
# ──────────────────────────────────────────────────────────
def should_send(session: Session, watchlist_id: int, alert_type: str) -> bool:
    """같은 (watchlist_id, alert_type) 쌍이 쿨다운 내 발송됐으면 False."""
    cooldown_hours = float(config.get("alerts.cooldown_hours", 24))
    # DB(func.now()) 가 naive UTC 로 저장하므로 비교 대상도 naive UTC 로 맞춤
    cutoff = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(
        hours=cooldown_hours
    )
    stmt = select(Alert).where(
        Alert.watchlist_id == watchlist_id,
        Alert.alert_type == alert_type,
        Alert.sent_at >= cutoff,
        Alert.delivery_status == "sent",
    )
    return session.execute(stmt).first() is None


def record_alert(
    session: Session,
    watchlist_id: int,
    alert_type: str,
    message: str,
    delivery_status: str,
) -> Alert:
    alert = Alert(
        watchlist_id=watchlist_id,
        alert_type=alert_type,
        message=message,
        delivery_status=delivery_status,
    )
    session.add(alert)
    session.commit()
    session.refresh(alert)
    return alert


# ──────────────────────────────────────────────────────────
# 텔레그램 발송
# ──────────────────────────────────────────────────────────
async def _send_async(token: str, chat_id: str, text: str) -> bool:
    from telegram import Bot
    from telegram.error import TelegramError

    try:
        bot = Bot(token=token)
        async with bot:
            await bot.send_message(chat_id=chat_id, text=text)
        return True
    except TelegramError as e:
        _LOGGER.error(f"Telegram API error: {e}")
        return False
    except Exception as e:
        _LOGGER.exception(f"텔레그램 발송 예외: {e}")
        return False


def send_telegram(token: str, chat_id: str, text: str) -> bool:
    """sync 래퍼. 실행 중 loop 가 있는 환경(Streamlit 등)도 고려."""
    try:
        return asyncio.run(_send_async(token, chat_id, text))
    except RuntimeError:
        loop = asyncio.new_event_loop()
        try:
            return loop.run_until_complete(_send_async(token, chat_id, text))
        finally:
            loop.close()


def get_telegram_credentials() -> tuple[Optional[str], Optional[str]]:
    """env 에서 토큰/chat_id 읽기. placeholder 값은 None 취급."""
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")
    if not token or token in ("your_bot_token_here", ""):
        token = None
    if not chat_id or chat_id in ("your_chat_id_here", ""):
        chat_id = None
    return token, chat_id


def is_configured() -> bool:
    token, chat_id = get_telegram_credentials()
    return bool(token and chat_id)
