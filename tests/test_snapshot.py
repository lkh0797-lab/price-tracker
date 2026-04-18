from datetime import date

import pytest

from src import snapshot, watchlist
from src.models import ObservationLog, PriceHistory


BASE_WL = {
    "ticker": "005930",
    "name": "삼성전자",
    "buy_target": 70000,
    "stop_loss": 65000,
    "target_1": 85000,
    "thesis": "60일 이평선 2차 테스트 + VCP 3차 수축 확인됨",
    "pattern_type": "VCP",
}


def _ohlcv(d: date, close: float, ticker: str = "005930") -> dict:
    return {
        "date": d,
        "open": close - 200,
        "high": close + 300,
        "low": close - 400,
        "close": close,
        "volume": 1234567,
    }


class TestUpsertPriceHistory:
    def test_insert_new(self, session):
        row, created = snapshot.upsert_price_history(
            session, "005930", _ohlcv(date(2026, 4, 17), 70000)
        )
        session.commit()
        assert created is True
        assert row.ticker == "005930"
        assert row.close == 70000
        all_rows = session.query(PriceHistory).all()
        assert len(all_rows) == 1

    def test_update_existing(self, session):
        # 먼저 insert
        snapshot.upsert_price_history(
            session, "005930", _ohlcv(date(2026, 4, 17), 70000)
        )
        session.commit()
        # 같은 (ticker, date) 재호출 → update
        row, created = snapshot.upsert_price_history(
            session, "005930", _ohlcv(date(2026, 4, 17), 71500)
        )
        session.commit()
        assert created is False
        assert row.close == 71500
        assert session.query(PriceHistory).count() == 1

    def test_different_dates_coexist(self, session):
        snapshot.upsert_price_history(
            session, "005930", _ohlcv(date(2026, 4, 16), 69800)
        )
        snapshot.upsert_price_history(
            session, "005930", _ohlcv(date(2026, 4, 17), 70500)
        )
        session.commit()
        assert session.query(PriceHistory).count() == 2


class TestRecentPrices:
    def test_empty(self, session):
        assert snapshot.get_recent_prices(session, "005930") == []
        assert snapshot.get_latest_price(session, "005930") is None

    def test_desc_order(self, session):
        for d, c in [
            (date(2026, 4, 15), 68000),
            (date(2026, 4, 16), 69500),
            (date(2026, 4, 17), 70200),
        ]:
            snapshot.upsert_price_history(session, "005930", _ohlcv(d, c))
        session.commit()
        rows = snapshot.get_recent_prices(session, "005930", limit=3)
        assert [r.date for r in rows] == [
            date(2026, 4, 17),
            date(2026, 4, 16),
            date(2026, 4, 15),
        ]
        assert snapshot.get_latest_price(session, "005930").close == 70200


class TestAutoTransition:
    def test_transitions_when_within_threshold(self, session):
        # 매수목표가 70000, 현재가 70500 → 근접도 +0.71% (< 3%)
        wl = watchlist.create_watchlist(session, BASE_WL)
        changed = snapshot.maybe_auto_transition(session, wl, 70500)
        session.commit()
        assert changed is True
        assert wl.status == "타점근접"
        # observation_log 기록 확인
        logs = session.query(ObservationLog).all()
        assert len(logs) == 1
        assert logs[0].event_type == "상태변경"
        assert "자동전환" in logs[0].note

    def test_no_transition_when_far(self, session):
        # 매수목표가 70000, 현재가 75000 → 근접도 +7.14% (> 3%)
        wl = watchlist.create_watchlist(session, BASE_WL)
        changed = snapshot.maybe_auto_transition(session, wl, 75000)
        session.commit()
        assert changed is False
        assert wl.status == "관찰중"
        assert session.query(ObservationLog).count() == 0

    def test_no_transition_when_already_near(self, session):
        wl = watchlist.create_watchlist(session, BASE_WL)
        wl.status = "타점근접"
        session.commit()
        changed = snapshot.maybe_auto_transition(session, wl, 70100)
        assert changed is False
        assert wl.status == "타점근접"
        # observation_log 도 기록되지 않음
        assert session.query(ObservationLog).count() == 0

    def test_no_transition_when_bought(self, session):
        wl = watchlist.create_watchlist(session, BASE_WL)
        wl.status = "매수완료"
        session.commit()
        changed = snapshot.maybe_auto_transition(session, wl, 70000)
        assert changed is False
        assert wl.status == "매수완료"

    def test_transitions_when_below_target(self, session):
        # 매수목표 70000, 현재가 68500 → -2.14% (< 3%)
        wl = watchlist.create_watchlist(session, BASE_WL)
        changed = snapshot.maybe_auto_transition(session, wl, 68500)
        session.commit()
        assert changed is True
        assert wl.status == "타점근접"

    def test_boundary_exactly_at_threshold(self, session):
        # auto_transition_pct = 3.0, 현재가 72100 → +3.0%
        wl = watchlist.create_watchlist(session, BASE_WL)
        changed = snapshot.maybe_auto_transition(session, wl, 72100)
        assert changed is True  # <= threshold 포함
