"""일일 가격 스냅샷 배치 (장 마감 후 18:00 이후 실행).

로직:
1. watchlist 전체 종목 조회
2. pykrx 로 최근 거래일 OHLCV 수집 (종목당 rate-limit sleep)
3. price_history 에 (ticker, date) upsert
4. 현재가가 매수목표가 ±proximity.auto_transition_pct 이내면 '타점근접' 자동전환
5. 로그: logs/daily_snapshot_YYYYMMDD.log

실행:
    python -m scripts.daily_snapshot
    또는
    scripts\\run_snapshot.bat
"""
from __future__ import annotations

import logging
import sys
from datetime import datetime
from pathlib import Path

# 프로젝트 루트를 sys.path 에 주입
_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from sqlalchemy import select  # noqa: E402

from src import data_collector, database, snapshot  # noqa: E402
from src.models import Watchlist  # noqa: E402


def _setup_logging() -> logging.Logger:
    log_dir = _ROOT / "logs"
    log_dir.mkdir(exist_ok=True)
    log_file = log_dir / f"daily_snapshot_{datetime.now():%Y%m%d}.log"

    logger = logging.getLogger("daily_snapshot")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()  # 재실행 시 핸들러 중복 방지

    fmt = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(message)s", datefmt="%Y-%m-%d %H:%M:%S"
    )
    fh = logging.FileHandler(log_file, encoding="utf-8")
    fh.setFormatter(fmt)
    sh = logging.StreamHandler()
    sh.setFormatter(fmt)
    logger.addHandler(fh)
    logger.addHandler(sh)
    return logger


def run() -> dict:
    logger = _setup_logging()
    logger.info("=" * 60)
    logger.info("일일 스냅샷 배치 시작")

    database.init_db()

    stats = {"total": 0, "success": 0, "failed": 0, "transitions": 0}

    with database.session_scope() as s:
        watchlist_rows = list(s.execute(select(Watchlist)).scalars())
        stats["total"] = len(watchlist_rows)
        logger.info(f"대상 종목 수: {stats['total']}")

        if stats["total"] == 0:
            logger.info("등록된 종목이 없습니다. 종료.")
            return stats

        for wl in watchlist_rows:
            try:
                ohlcv = data_collector.get_latest_ohlcv(wl.ticker)
                if ohlcv is None:
                    logger.warning(f"[SKIP] {wl.ticker} {wl.name}: OHLCV 없음")
                    stats["failed"] += 1
                    continue

                _, created = snapshot.upsert_price_history(s, wl.ticker, ohlcv)
                stats["success"] += 1

                tag = "INSERT" if created else "UPDATE"
                logger.info(
                    f"[{tag}] {wl.ticker} {wl.name}: "
                    f"{ohlcv['date']} close={ohlcv['close']:,.0f}"
                )

                if snapshot.maybe_auto_transition(
                    s, wl, ohlcv["close"], logger=logger
                ):
                    stats["transitions"] += 1

            except Exception as e:
                logger.exception(f"[ERROR] {wl.ticker} {wl.name}: {e}")
                stats["failed"] += 1

    logger.info(
        f"스냅샷 완료 — total={stats['total']}, success={stats['success']}, "
        f"failed={stats['failed']}, transitions={stats['transitions']}"
    )

    # ── 알림 체크 연동 ────────────────────────────────
    try:
        from scripts import check_alerts

        alert_stats = check_alerts.run()
        stats["alerts"] = alert_stats
    except Exception as e:
        logger.exception(f"알림 체크 단계 실패: {e}")
        stats["alerts"] = {"error": str(e)}

    logger.info("=" * 60)
    return stats


if __name__ == "__main__":
    result = run()
    # 실패가 있으면 non-zero exit code (스케줄러에서 감지 가능)
    sys.exit(1 if result["failed"] > 0 else 0)
