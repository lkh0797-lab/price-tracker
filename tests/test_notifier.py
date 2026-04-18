from datetime import datetime, timedelta, timezone

import pytest

from src import notifier
from src.models import Alert


class TestDetermineAlertType:
    def test_touch_within_1pct(self):
        assert notifier.determine_alert_type(0.5, "관찰중", 100, 95) == "터치"
        assert notifier.determine_alert_type(-0.9, "관찰중", 100, 95) == "터치"

    def test_3pct_band(self):
        assert notifier.determine_alert_type(2.0, "관찰중", 100, 95) == "근접_3pct"
        assert notifier.determine_alert_type(-2.5, "관찰중", 100, 95) == "근접_3pct"

    def test_5pct_band(self):
        assert notifier.determine_alert_type(4.0, "관찰중", 100, 95) == "근접_5pct"
        assert notifier.determine_alert_type(-4.99, "관찰중", 100, 95) == "근접_5pct"

    def test_none_when_far(self):
        assert notifier.determine_alert_type(7.0, "관찰중", 100, 95) is None
        assert notifier.determine_alert_type(-10.0, "관찰중", 100, 95) is None

    def test_stoploss_for_bought(self):
        # status=='매수완료' 이고 current < stop_loss → 손절터치 (근접도 무관)
        assert (
            notifier.determine_alert_type(20.0, "매수완료", 94, 95) == "손절터치"
        )

    def test_stoploss_ignored_for_not_bought(self):
        # 매수완료 아니면 손절터치 안 뜨고, 근접도 기준으로 결정
        assert (
            notifier.determine_alert_type(0.5, "관찰중", 94, 95) == "터치"
        )
        # 근접도도 안 맞으면 None
        assert notifier.determine_alert_type(15.0, "관찰중", 94, 95) is None

    def test_bought_but_above_stop_uses_proximity(self):
        # 매수완료라도 손절 미터치면 근접도 로직
        assert notifier.determine_alert_type(0.3, "매수완료", 100, 95) == "터치"
        assert notifier.determine_alert_type(10.0, "매수완료", 100, 95) is None


class TestFormatMessage:
    def _info(self, **override):
        base = {
            "ticker": "005930",
            "name": "삼성전자",
            "current_price": 70050,
            "change_pct": 1.23,
            "buy_target": 70000,
            "proximity_pct": 0.07,
            "rr_ratio": 3.0,
            "thesis": "60일 이평선 2차 테스트 + VCP 3차 수축",
            "obs_days": 45,
        }
        base.update(override)
        return base

    def test_touch(self):
        msg = notifier.format_alert_message("터치", self._info())
        assert "🎯 매수 타점 터치" in msg
        assert "삼성전자" in msg
        assert "005930" in msg
        assert "70,050" in msg
        assert "+1.23%" in msg
        assert "관찰 45일차" in msg

    def test_3pct(self):
        msg = notifier.format_alert_message("근접_3pct", self._info())
        assert "±3%" in msg

    def test_stop_loss(self):
        msg = notifier.format_alert_message("손절터치", self._info())
        assert "🛑" in msg

    def test_missing_change(self):
        info = self._info()
        info["change_pct"] = None
        msg = notifier.format_alert_message("터치", info)
        # change_pct 가 None 이어도 에러 없이 포맷됨
        assert "삼성전자" in msg


class TestShouldSend:
    def test_no_history_allows(self, session):
        assert notifier.should_send(session, 1, "터치") is True

    def test_recent_sent_blocks(self, session):
        session.add(
            Alert(
                watchlist_id=1,
                alert_type="터치",
                message="x",
                delivery_status="sent",
            )
        )
        session.commit()
        assert notifier.should_send(session, 1, "터치") is False

    def test_different_type_allows(self, session):
        session.add(
            Alert(
                watchlist_id=1,
                alert_type="터치",
                message="x",
                delivery_status="sent",
            )
        )
        session.commit()
        assert notifier.should_send(session, 1, "근접_3pct") is True

    def test_different_watchlist_allows(self, session):
        session.add(
            Alert(
                watchlist_id=1,
                alert_type="터치",
                message="x",
                delivery_status="sent",
            )
        )
        session.commit()
        assert notifier.should_send(session, 2, "터치") is True

    def test_failed_delivery_doesnt_block(self, session):
        session.add(
            Alert(
                watchlist_id=1,
                alert_type="터치",
                message="x",
                delivery_status="failed",
            )
        )
        session.commit()
        assert notifier.should_send(session, 1, "터치") is True

    def test_old_record_doesnt_block(self, session):
        old = Alert(
            watchlist_id=1,
            alert_type="터치",
            message="x",
            delivery_status="sent",
        )
        session.add(old)
        session.commit()
        # sent_at 을 25시간 전으로 조작
        old.sent_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(
            hours=25
        )
        session.commit()
        assert notifier.should_send(session, 1, "터치") is True


class TestCredentials:
    def test_placeholder_returns_none(self, monkeypatch):
        monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "your_bot_token_here")
        monkeypatch.setenv("TELEGRAM_CHAT_ID", "your_chat_id_here")
        t, c = notifier.get_telegram_credentials()
        assert t is None and c is None
        assert notifier.is_configured() is False

    def test_real_values(self, monkeypatch):
        monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "1234:abc")
        monkeypatch.setenv("TELEGRAM_CHAT_ID", "9999")
        t, c = notifier.get_telegram_credentials()
        assert t == "1234:abc"
        assert c == "9999"
        assert notifier.is_configured() is True

    def test_missing_env(self, monkeypatch):
        monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
        monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
        t, c = notifier.get_telegram_credentials()
        assert t is None and c is None


class TestRecordAlert:
    def test_record(self, session):
        alert = notifier.record_alert(
            session, 1, "터치", "테스트 메시지", "sent"
        )
        assert alert.id is not None
        assert alert.alert_type == "터치"
        assert alert.delivery_status == "sent"
