"""일일 스냅샷 핵심 로직 (테스트 가능한 순수 함수 모음).

scripts/daily_snapshot.py 는 이 모듈을 호출하는 얇은 CLI 래퍼.
"""
from __future__ import annotations

import logging
from datetime import date as date_type
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from src import analyzer, config
from src.models import ObservationLog, PriceHistory, Watchlist


def get_recent_prices(
    session: Session, ticker: str, limit: int = 2
) -> list[PriceHistory]:
    """최신 N건의 price_history 조회 (date DESC)."""
    return list(
        session.execute(
            select(PriceHistory)
            .where(PriceHistory.ticker == ticker)
            .order_by(PriceHistory.date.desc())
            .limit(limit)
        ).scalars()
    )


def get_latest_price(session: Session, ticker: str) -> Optional[PriceHistory]:
    rows = get_recent_prices(session, ticker, limit=1)
    return rows[0] if rows else None


def upsert_price_history(
    session: Session, ticker: str, ohlcv: dict
) -> tuple[PriceHistory, bool]:
    """price_history 에 (ticker, date) 키로 upsert.

    Returns:
        (row, created) — created 가 True 면 신규 insert.
    """
    existing = session.execute(
        select(PriceHistory).where(
            PriceHistory.ticker == ticker,
            PriceHistory.date == ohlcv["date"],
        )
    ).scalar_one_or_none()

    if existing is None:
        row = PriceHistory(
            ticker=ticker,
            date=ohlcv["date"],
            open=ohlcv.get("open"),
            high=ohlcv.get("high"),
            low=ohlcv.get("low"),
            close=ohlcv["close"],
            volume=ohlcv.get("volume"),
        )
        session.add(row)
        return row, True

    existing.open = ohlcv.get("open")
    existing.high = ohlcv.get("high")
    existing.low = ohlcv.get("low")
    existing.close = ohlcv["close"]
    existing.volume = ohlcv.get("volume")
    return existing, False


def maybe_auto_transition(
    session: Session,
    wl: Watchlist,
    current_price: float,
    *,
    logger: Optional[logging.Logger] = None,
) -> bool:
    """status=='관찰중' + 근접도 임계치 이내 → '타점근접' 자동 전환.

    observation_log 에 '상태변경' 이벤트 기록. 전환됐으면 True 반환.
    """
    if wl.status != "관찰중":
        return False

    threshold = float(config.get("proximity.auto_transition_pct", 3.0))
    proximity = analyzer.calculate_proximity(current_price, wl.buy_target)
    if abs(proximity) > threshold:
        return False

    prev = wl.status
    wl.status = "타점근접"
    session.add(
        ObservationLog(
            watchlist_id=wl.id,
            date=date_type.today(),
            event_type="상태변경",
            price=current_price,
            note=f"{prev} → 타점근접 자동전환 (근접도 {proximity:+.2f}%)",
        )
    )
    if logger:
        logger.info(
            f"[상태전환] {wl.ticker} {wl.name}: {prev} → 타점근접 "
            f"(현재가 {current_price:,.0f}, 근접도 {proximity:+.2f}%)"
        )
    return True
