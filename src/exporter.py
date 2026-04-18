"""Excel 내보내기 — watchlist 스냅샷을 3개 시트로 저장.

시트 구성:
- 관심종목: 전체 watchlist + 현재가/근접도
- 타점근접: |proximity| <= yellow_pct 필터
- 가격이력: 관심종목의 price_history 최근 N일 (config.export.history_days, 기본 30)

출력 경로: config.export.folder / watchlist_YYYYMMDD.xlsx
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from src import analyzer, config, snapshot
from src.models import PriceHistory, Watchlist


WATCHLIST_COLUMNS = [
    "ticker",
    "name",
    "status",
    "pattern_type",
    "observation_start",
    "obs_days",
    "buy_target",
    "stop_loss",
    "target_1",
    "target_2",
    "rr_ratio",
    "current_price",
    "latest_date",
    "proximity_pct",
    "proximity_level",
    "thesis",
]

HISTORY_COLUMNS = ["ticker", "name", "date", "open", "high", "low", "close", "volume"]


def _build_watchlist_rows(session: Session) -> list[dict]:
    """Watchlist 전체를 최신가 포함 dict 리스트로 변환."""
    wls = list(session.execute(select(Watchlist)).scalars())
    today = date.today()
    rows: list[dict] = []
    for wl in wls:
        latest = snapshot.get_latest_price(session, wl.ticker)
        current = latest.close if latest else None
        latest_date = latest.date if latest else None
        proximity = (
            analyzer.calculate_proximity(current, wl.buy_target)
            if current is not None
            else None
        )
        level = (
            analyzer.classify_proximity_level(proximity)
            if proximity is not None
            else None
        )
        rows.append(
            {
                "ticker": wl.ticker,
                "name": wl.name,
                "status": wl.status,
                "pattern_type": wl.pattern_type,
                "observation_start": wl.observation_start,
                "obs_days": (today - wl.observation_start).days,
                "buy_target": wl.buy_target,
                "stop_loss": wl.stop_loss,
                "target_1": wl.target_1,
                "target_2": wl.target_2,
                "rr_ratio": wl.rr_ratio,
                "current_price": current,
                "latest_date": latest_date,
                "proximity_pct": (
                    round(proximity, 2) if proximity is not None else None
                ),
                "proximity_level": level,
                "thesis": wl.thesis,
            }
        )
    return rows


def _build_near_rows(watchlist_rows: list[dict]) -> list[dict]:
    """|proximity| <= yellow_pct 이내 필터. proximity 없는 건 제외."""
    yellow = float(config.get("proximity.yellow_pct", 5.0))
    return [
        r
        for r in watchlist_rows
        if r["proximity_pct"] is not None and abs(r["proximity_pct"]) <= yellow
    ]


def _build_history_rows(session: Session, days: int) -> list[dict]:
    """관심종목의 price_history 최근 N일치."""
    cutoff = date.today() - timedelta(days=days)
    wls = list(session.execute(select(Watchlist)).scalars())
    ticker_to_name = {wl.ticker: wl.name for wl in wls}
    if not ticker_to_name:
        return []

    stmt = (
        select(PriceHistory)
        .where(
            PriceHistory.ticker.in_(list(ticker_to_name.keys())),
            PriceHistory.date >= cutoff,
        )
        .order_by(PriceHistory.ticker, PriceHistory.date.desc())
    )
    rows = []
    for ph in session.execute(stmt).scalars():
        rows.append(
            {
                "ticker": ph.ticker,
                "name": ticker_to_name.get(ph.ticker, ""),
                "date": ph.date,
                "open": ph.open,
                "high": ph.high,
                "low": ph.low,
                "close": ph.close,
                "volume": ph.volume,
            }
        )
    return rows


def export_watchlist_snapshot(
    session: Session,
    *,
    output_path: Optional[Path] = None,
    history_days: Optional[int] = None,
) -> Path:
    """Excel 파일 생성하고 Path 반환.

    Args:
        session: SQLAlchemy session
        output_path: 지정 안 하면 config.export.folder/watchlist_YYYYMMDD.xlsx
        history_days: 가격이력 시트 lookback. 기본 config.export.history_days(30)
    """
    if history_days is None:
        history_days = int(config.get("export.history_days", 30))

    if output_path is None:
        folder = Path(config.get("export.folder", "exports"))
        folder.mkdir(parents=True, exist_ok=True)
        output_path = folder / f"watchlist_{datetime.now():%Y%m%d}.xlsx"
    else:
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

    wl_rows = _build_watchlist_rows(session)
    near_rows = _build_near_rows(wl_rows)
    hist_rows = _build_history_rows(session, days=history_days)

    df_wl = pd.DataFrame(wl_rows, columns=WATCHLIST_COLUMNS)
    df_near = pd.DataFrame(near_rows, columns=WATCHLIST_COLUMNS)
    df_hist = pd.DataFrame(hist_rows, columns=HISTORY_COLUMNS)

    # 타점근접 시트: proximity 절대값 오름차순
    if not df_near.empty:
        df_near = df_near.reindex(
            df_near["proximity_pct"].abs().sort_values().index
        ).reset_index(drop=True)

    with pd.ExcelWriter(output_path, engine="openpyxl") as writer:
        df_wl.to_excel(writer, sheet_name="관심종목", index=False)
        df_near.to_excel(writer, sheet_name="타점근접", index=False)
        df_hist.to_excel(writer, sheet_name="가격이력", index=False)

    return output_path
