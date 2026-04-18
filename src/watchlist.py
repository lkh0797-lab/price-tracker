"""관심종목 CRUD + 등록 검증. Session 주입 패턴(테스트 용이)."""
from __future__ import annotations

from datetime import date as date_type
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from src import analyzer, config
from src.models import Watchlist


class ValidationError(ValueError):
    """watchlist 등록/수정 검증 실패."""


def _to_float(v: Any) -> Optional[float]:
    if v in (None, ""):
        return None
    return float(v)


def validate_watchlist_data(
    data: dict, *, allow_skip_rr_gate: bool = False
) -> list[str]:
    """모든 검증 에러를 한 번에 수집해 반환. 빈 리스트면 통과."""
    errors: list[str] = []

    for f in ("ticker", "name", "buy_target", "stop_loss", "target_1", "thesis"):
        if data.get(f) in (None, ""):
            errors.append(f"필수 항목 누락: {f}")

    try:
        buy = _to_float(data.get("buy_target"))
        stop = _to_float(data.get("stop_loss"))
        t1 = _to_float(data.get("target_1"))
    except (TypeError, ValueError):
        errors.append("가격 입력이 숫자가 아닙니다.")
        return errors

    if buy is None or stop is None or t1 is None:
        return errors

    if buy <= stop:
        errors.append("매수 목표가는 손절가보다 커야 합니다.")
    if t1 <= buy:
        errors.append("1차 목표가는 매수 목표가보다 커야 합니다.")

    t2_raw = data.get("target_2")
    if t2_raw not in (None, ""):
        try:
            t2 = float(t2_raw)
            if t2 <= t1:
                errors.append("2차 목표가는 1차 목표가보다 커야 합니다.")
        except (TypeError, ValueError):
            errors.append("2차 목표가가 숫자가 아닙니다.")

    thesis = data.get("thesis") or ""
    min_len = int(config.get("watchlist.thesis_min_length", 20))
    if len(thesis.strip()) < min_len:
        errors.append(f"매수 근거는 최소 {min_len}자 이상이어야 합니다.")

    statuses = config.get("watchlist.statuses", []) or []
    status = data.get("status")
    if status and statuses and status not in statuses:
        errors.append(f"상태 값이 올바르지 않습니다: {status}")

    patterns = config.get("watchlist.patterns", []) or []
    pt = data.get("pattern_type")
    if pt and patterns and pt not in patterns:
        errors.append(f"패턴 타입이 올바르지 않습니다: {pt}")

    # R:R 게이트 — 가격 검증을 이미 통과한 경우에만 의미 있음
    if buy > stop and t1 > buy:
        rr = analyzer.calculate_rr_ratio(buy, stop, t1)
        if not analyzer.meets_rr_gate(rr) and not allow_skip_rr_gate:
            minimum = config.get("watchlist.rr_ratio_min", 3.0)
            errors.append(
                f"R:R {rr} — 최소 기준 1:{minimum} 미달. "
                "확인 체크 후 재시도하세요."
            )

    return errors


def create_watchlist(
    session: Session,
    data: dict,
    *,
    allow_skip_rr_gate: bool = False,
) -> Watchlist:
    errors = validate_watchlist_data(data, allow_skip_rr_gate=allow_skip_rr_gate)
    if errors:
        raise ValidationError("; ".join(errors))

    ticker = str(data["ticker"]).strip()
    existing = session.execute(
        select(Watchlist).where(Watchlist.ticker == ticker)
    ).scalar_one_or_none()
    if existing is not None:
        raise ValidationError(f"이미 등록된 종목: {ticker}")

    buy = float(data["buy_target"])
    stop = float(data["stop_loss"])
    t1 = float(data["target_1"])
    rr = analyzer.calculate_rr_ratio(buy, stop, t1)

    row = Watchlist(
        ticker=ticker,
        name=str(data["name"]).strip(),
        observation_start=data.get("observation_start") or date_type.today(),
        buy_target=buy,
        stop_loss=stop,
        target_1=t1,
        target_2=(float(data["target_2"]) if data.get("target_2") not in (None, "") else None),
        rr_ratio=rr,
        thesis=str(data["thesis"]).strip(),
        pattern_type=data.get("pattern_type"),
        status=data.get("status") or config.get("watchlist.default_status", "관찰중"),
    )
    session.add(row)
    session.commit()
    session.refresh(row)
    return row


def list_watchlist(
    session: Session, status: Optional[str] = None
) -> list[Watchlist]:
    stmt = select(Watchlist).order_by(Watchlist.created_at.desc())
    if status:
        stmt = stmt.where(Watchlist.status == status)
    return list(session.execute(stmt).scalars())


def get_by_id(session: Session, watch_id: int) -> Optional[Watchlist]:
    return session.get(Watchlist, watch_id)


def get_by_ticker(session: Session, ticker: str) -> Optional[Watchlist]:
    return session.execute(
        select(Watchlist).where(Watchlist.ticker == ticker)
    ).scalar_one_or_none()


def update_watchlist(
    session: Session,
    watch_id: int,
    data: dict,
    *,
    allow_skip_rr_gate: bool = False,
) -> Watchlist:
    row = session.get(Watchlist, watch_id)
    if row is None:
        raise ValidationError(f"존재하지 않는 id: {watch_id}")

    merged = {
        "ticker": data.get("ticker", row.ticker),
        "name": data.get("name", row.name),
        "buy_target": data.get("buy_target", row.buy_target),
        "stop_loss": data.get("stop_loss", row.stop_loss),
        "target_1": data.get("target_1", row.target_1),
        "target_2": data.get("target_2", row.target_2),
        "thesis": data.get("thesis", row.thesis),
        "pattern_type": data.get("pattern_type", row.pattern_type),
        "status": data.get("status", row.status),
    }
    errors = validate_watchlist_data(merged, allow_skip_rr_gate=allow_skip_rr_gate)
    if errors:
        raise ValidationError("; ".join(errors))

    for k, v in data.items():
        if k in ("id", "created_at", "updated_at", "rr_ratio"):
            continue
        if hasattr(row, k):
            setattr(row, k, v)

    row.rr_ratio = analyzer.calculate_rr_ratio(
        float(row.buy_target), float(row.stop_loss), float(row.target_1)
    )
    session.commit()
    session.refresh(row)
    return row


def delete_watchlist(session: Session, watch_id: int) -> None:
    row = session.get(Watchlist, watch_id)
    if row is None:
        raise ValidationError(f"존재하지 않는 id: {watch_id}")
    session.delete(row)
    session.commit()
