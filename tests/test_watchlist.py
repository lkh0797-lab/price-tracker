import pytest

from src import watchlist
from src.watchlist import ValidationError


BASE = {
    "ticker": "005930",
    "name": "삼성전자",
    "buy_target": 70000,
    "stop_loss": 65000,
    "target_1": 85000,
    "thesis": "60일 이평선 2차 테스트 + VCP 3차 수축 확인됨",
    "pattern_type": "VCP",
}


class TestCreate:
    def test_basic_success(self, session):
        row = watchlist.create_watchlist(session, BASE)
        assert row.id is not None
        assert row.ticker == "005930"
        assert row.name == "삼성전자"
        # (85000-70000)/(70000-65000) = 3.0
        assert row.rr_ratio == 3.0
        assert row.status == "관찰중"  # default from config

    def test_rr_auto_calculated(self, session):
        data = {**BASE, "target_1": 100000}  # reward=30k, risk=5k → 6.0
        row = watchlist.create_watchlist(session, data)
        assert row.rr_ratio == 6.0

    def test_rejects_low_rr_without_override(self, session):
        data = {**BASE, "target_1": 72000}  # rr = 2000/5000 = 0.4
        with pytest.raises(ValidationError, match="R:R"):
            watchlist.create_watchlist(session, data)

    def test_accepts_low_rr_with_override(self, session):
        data = {**BASE, "target_1": 72000}
        row = watchlist.create_watchlist(session, data, allow_skip_rr_gate=True)
        assert row.rr_ratio == 0.4

    def test_rejects_buy_below_stop(self, session):
        data = {**BASE, "buy_target": 60000}
        with pytest.raises(ValidationError, match="손절가보다"):
            watchlist.create_watchlist(session, data)

    def test_rejects_target_below_buy(self, session):
        data = {**BASE, "target_1": 65000}
        with pytest.raises(ValidationError, match="1차 목표가"):
            watchlist.create_watchlist(session, data)

    def test_rejects_short_thesis(self, session):
        data = {**BASE, "thesis": "너무짧음"}
        with pytest.raises(ValidationError, match="매수 근거"):
            watchlist.create_watchlist(session, data)

    def test_rejects_duplicate_ticker(self, session):
        watchlist.create_watchlist(session, BASE)
        with pytest.raises(ValidationError, match="이미 등록"):
            watchlist.create_watchlist(session, BASE)

    def test_rejects_invalid_status(self, session):
        data = {**BASE, "status": "이상한상태"}
        with pytest.raises(ValidationError, match="상태"):
            watchlist.create_watchlist(session, data)

    def test_rejects_invalid_pattern(self, session):
        data = {**BASE, "pattern_type": "아무패턴"}
        with pytest.raises(ValidationError, match="패턴"):
            watchlist.create_watchlist(session, data)

    def test_rejects_t2_below_t1(self, session):
        data = {**BASE, "target_2": 80000}  # t2 < t1(85000)
        with pytest.raises(ValidationError, match="2차 목표가"):
            watchlist.create_watchlist(session, data)


class TestListAndGet:
    def test_list_empty(self, session):
        assert watchlist.list_watchlist(session) == []

    def test_list_multiple(self, session):
        watchlist.create_watchlist(session, BASE)
        watchlist.create_watchlist(
            session, {**BASE, "ticker": "000660", "name": "SK하이닉스"}
        )
        rows = watchlist.list_watchlist(session)
        assert len(rows) == 2

    def test_list_filter_by_status(self, session):
        watchlist.create_watchlist(session, BASE)
        assert len(watchlist.list_watchlist(session, status="관찰중")) == 1
        assert watchlist.list_watchlist(session, status="매수완료") == []

    def test_get_by_ticker(self, session):
        watchlist.create_watchlist(session, BASE)
        row = watchlist.get_by_ticker(session, "005930")
        assert row is not None
        assert row.name == "삼성전자"

    def test_get_by_ticker_not_found(self, session):
        assert watchlist.get_by_ticker(session, "999999") is None


class TestUpdate:
    def test_update_status(self, session):
        row = watchlist.create_watchlist(session, BASE)
        updated = watchlist.update_watchlist(session, row.id, {"status": "타점근접"})
        assert updated.status == "타점근접"

    def test_update_recalculates_rr(self, session):
        row = watchlist.create_watchlist(session, BASE)
        updated = watchlist.update_watchlist(session, row.id, {"target_1": 95000})
        # (95000-70000)/(70000-65000) = 5.0
        assert updated.rr_ratio == 5.0

    def test_update_rejects_invalid_change(self, session):
        row = watchlist.create_watchlist(session, BASE)
        with pytest.raises(ValidationError, match="손절가"):
            watchlist.update_watchlist(session, row.id, {"buy_target": 60000})

    def test_update_nonexistent_id(self, session):
        with pytest.raises(ValidationError, match="존재하지 않는"):
            watchlist.update_watchlist(session, 9999, {"status": "보류"})


class TestDelete:
    def test_delete(self, session):
        row = watchlist.create_watchlist(session, BASE)
        watchlist.delete_watchlist(session, row.id)
        assert watchlist.get_by_id(session, row.id) is None

    def test_delete_nonexistent(self, session):
        with pytest.raises(ValidationError):
            watchlist.delete_watchlist(session, 9999)
