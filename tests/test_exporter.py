from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import pytest

from src import exporter, snapshot, watchlist


BASE_WL = {
    "ticker": "005930",
    "name": "삼성전자",
    "buy_target": 70000,
    "stop_loss": 65000,
    "target_1": 85000,
    "thesis": "60일 이평선 2차 테스트 + VCP 3차 수축 확인됨",
    "pattern_type": "VCP",
}

OTHER_WL = {
    "ticker": "000660",
    "name": "SK하이닉스",
    "buy_target": 200000,
    "stop_loss": 180000,
    "target_1": 260000,
    "thesis": "반도체 사이클 바닥 확인 + 신고가 돌파 대기",
    "pattern_type": "신고가",
}


def _ohlcv(d: date, close: float) -> dict:
    return {
        "date": d,
        "open": close - 200,
        "high": close + 300,
        "low": close - 400,
        "close": close,
        "volume": 1234567,
    }


class TestExport:
    def test_creates_file_with_three_sheets(self, session, tmp_path):
        wl = watchlist.create_watchlist(session, BASE_WL)
        snapshot.upsert_price_history(
            session, wl.ticker, _ohlcv(date.today(), 70100)
        )
        session.commit()

        out = exporter.export_watchlist_snapshot(
            session, output_path=tmp_path / "out.xlsx"
        )
        assert out.exists()
        xls = pd.ExcelFile(out)
        assert set(xls.sheet_names) == {"관심종목", "타점근접", "가격이력"}

    def test_watchlist_sheet_includes_current_price_and_proximity(
        self, session, tmp_path
    ):
        wl = watchlist.create_watchlist(session, BASE_WL)
        snapshot.upsert_price_history(
            session, wl.ticker, _ohlcv(date.today(), 70700)
        )
        session.commit()

        out = exporter.export_watchlist_snapshot(
            session, output_path=tmp_path / "out.xlsx"
        )
        df = pd.read_excel(out, sheet_name="관심종목", dtype={"ticker": str})
        assert df.iloc[0]["ticker"] == "005930"
        assert df.iloc[0]["current_price"] == 70700
        # proximity = (70700-70000)/70000*100 = 1.0
        assert df.iloc[0]["proximity_pct"] == pytest.approx(1.0, abs=0.01)

    def test_near_sheet_filters_within_yellow(self, session, tmp_path):
        # 삼성전자: 70100 → +0.14% (yellow 이내)
        # SK: 220000 → +10% (yellow 밖)
        wl1 = watchlist.create_watchlist(session, BASE_WL)
        wl2 = watchlist.create_watchlist(session, OTHER_WL)
        snapshot.upsert_price_history(session, wl1.ticker, _ohlcv(date.today(), 70100))
        snapshot.upsert_price_history(session, wl2.ticker, _ohlcv(date.today(), 220000))
        session.commit()

        out = exporter.export_watchlist_snapshot(
            session, output_path=tmp_path / "out.xlsx"
        )
        near = pd.read_excel(out, sheet_name="타점근접", dtype={"ticker": str})
        assert len(near) == 1
        assert near.iloc[0]["ticker"] == "005930"

    def test_near_sheet_excludes_no_price(self, session, tmp_path):
        # 가격 데이터 없으면 타점근접에서 제외 (proximity 계산 불가)
        watchlist.create_watchlist(session, BASE_WL)
        session.commit()
        out = exporter.export_watchlist_snapshot(
            session, output_path=tmp_path / "out.xlsx"
        )
        near = pd.read_excel(out, sheet_name="타점근접")
        assert near.empty

    def test_history_sheet_respects_lookback(self, session, tmp_path):
        wl = watchlist.create_watchlist(session, BASE_WL)
        today = date.today()
        # 오늘 + 10일 전 + 60일 전 → lookback=30 이면 마지막은 제외
        for delta, price in [(0, 70000), (10, 69000), (60, 65000)]:
            snapshot.upsert_price_history(
                session, wl.ticker, _ohlcv(today - timedelta(days=delta), price)
            )
        session.commit()
        out = exporter.export_watchlist_snapshot(
            session, output_path=tmp_path / "out.xlsx", history_days=30
        )
        hist = pd.read_excel(out, sheet_name="가격이력")
        assert len(hist) == 2
        assert 65000 not in hist["close"].tolist()

    def test_history_sheet_empty_when_no_prices(self, session, tmp_path):
        watchlist.create_watchlist(session, BASE_WL)
        session.commit()
        out = exporter.export_watchlist_snapshot(
            session, output_path=tmp_path / "out.xlsx"
        )
        hist = pd.read_excel(out, sheet_name="가격이력")
        assert hist.empty

    def test_empty_watchlist_still_produces_file(self, session, tmp_path):
        out = exporter.export_watchlist_snapshot(
            session, output_path=tmp_path / "out.xlsx"
        )
        assert out.exists()
        for sheet in ("관심종목", "타점근접", "가격이력"):
            df = pd.read_excel(out, sheet_name=sheet)
            assert df.empty

    def test_default_path_uses_config_folder(self, session, tmp_path, monkeypatch):
        # config.export.folder 를 임시 경로로 바꿔 기본 경로 동작 확인
        from src import config as cfg

        monkeypatch.setattr(
            cfg, "get", lambda p, default=None: (
                str(tmp_path) if p == "export.folder"
                else (5.0 if p == "proximity.yellow_pct" else
                      (30 if p == "export.history_days" else default))
            )
        )
        watchlist.create_watchlist(session, BASE_WL)
        session.commit()
        out = exporter.export_watchlist_snapshot(session)
        assert out.parent == tmp_path
        assert out.name.startswith("watchlist_")
        assert out.name.endswith(".xlsx")

    def test_near_sheet_sorted_by_proximity_abs(self, session, tmp_path):
        wl1 = watchlist.create_watchlist(session, BASE_WL)
        wl2 = watchlist.create_watchlist(session, OTHER_WL)
        # 삼성전자: +2% (70000 → 71400)
        # SK: +0.5% (200000 → 201000)
        snapshot.upsert_price_history(session, wl1.ticker, _ohlcv(date.today(), 71400))
        snapshot.upsert_price_history(session, wl2.ticker, _ohlcv(date.today(), 201000))
        session.commit()

        out = exporter.export_watchlist_snapshot(
            session, output_path=tmp_path / "out.xlsx"
        )
        near = pd.read_excel(out, sheet_name="타점근접", dtype={"ticker": str})
        # abs(proximity) 오름차순 → SK(0.5) 가 먼저
        assert near.iloc[0]["ticker"] == "000660"
        assert near.iloc[1]["ticker"] == "005930"
