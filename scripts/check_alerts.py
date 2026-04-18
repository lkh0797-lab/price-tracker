"""알림 체크 + 텔레그램 발송. daily_snapshot 이후 또는 수동 실행.

실행:
    python -m scripts.check_alerts
"""
from __future__ import annotations

import logging
import sys
from datetime import date
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from sqlalchemy import select  # noqa: E402

from src import analyzer, database, notifier, snapshot  # noqa: E402
from src.models import Watchlist  # noqa: E402


def _setup_logging() -> logging.Logger:
    logger = logging.getLogger("check_alerts")
    if logger.handlers:
        return logger
    logger.setLevel(logging.INFO)
    sh = logging.StreamHandler()
    sh.setFormatter(
        logging.Formatter(
            "%(asctime)s [%(levelname)s] %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
    )
    logger.addHandler(sh)
    return logger


def run() -> dict:
    logger = _setup_logging()
    logger.info("-" * 60)
    logger.info("알림 체크 시작")

    stats = {"total": 0, "sent": 0, "skipped_cooldown": 0, "no_trigger": 0, "failed": 0, "no_price": 0}

    token, chat_id = notifier.get_telegram_credentials()
    tg_enabled = bool(token and chat_id)
    if not tg_enabled:
        logger.warning(
            "텔레그램 미설정 — .env 에 TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID 입력 시 발송됩니다. "
            "지금은 트리거 조건만 기록하고 실제 발송은 스킵합니다."
        )

    database.init_db()

    with database.session_scope() as s:
        wls = list(s.execute(select(Watchlist)).scalars())
        stats["total"] = len(wls)

        for wl in wls:
            recent = snapshot.get_recent_prices(s, wl.ticker, limit=2)
            if not recent:
                logger.info(f"[SKIP] {wl.ticker} {wl.name}: 가격 데이터 없음")
                stats["no_price"] += 1
                continue

            current = recent[0].close
            prev = recent[1].close if len(recent) >= 2 else None
            change_pct = (
                ((current - prev) / prev * 100) if prev else None
            )
            proximity = analyzer.calculate_proximity(current, wl.buy_target)

            alert_type = notifier.determine_alert_type(
                proximity, wl.status, current, wl.stop_loss
            )
            if not alert_type:
                stats["no_trigger"] += 1
                continue

            if not notifier.should_send(s, wl.id, alert_type):
                logger.info(
                    f"[쿨다운] {wl.ticker} {wl.name}: {alert_type} 24h 내 발송됨"
                )
                stats["skipped_cooldown"] += 1
                continue

            info = {
                "ticker": wl.ticker,
                "name": wl.name,
                "current_price": current,
                "change_pct": change_pct,
                "buy_target": wl.buy_target,
                "proximity_pct": proximity,
                "rr_ratio": wl.rr_ratio,
                "thesis": wl.thesis,
                "obs_days": (date.today() - wl.observation_start).days,
            }
            message = notifier.format_alert_message(alert_type, info)

            if tg_enabled:
                ok = notifier.send_telegram(token, chat_id, message)
                delivery_status = "sent" if ok else "failed"
                notifier.record_alert(s, wl.id, alert_type, message, delivery_status)
                if ok:
                    logger.info(f"[발송] {wl.ticker} {wl.name}: {alert_type}")
                    stats["sent"] += 1
                else:
                    logger.error(f"[실패] {wl.ticker} {wl.name}: {alert_type}")
                    stats["failed"] += 1
            else:
                # 미설정 상태 — 메시지는 표시하되 alerts 테이블에는 기록 안 함
                # (기록하면 나중에 토큰 설정 후에도 쿨다운 걸림)
                logger.info(
                    f"[미발송/미설정] {wl.ticker} {wl.name}: {alert_type}\n"
                    f"{message}"
                )
                stats["failed"] += 1

    logger.info(f"알림 체크 완료 — {stats}")
    logger.info("-" * 60)
    return stats


if __name__ == "__main__":
    run()
