"""pykrx 래퍼. rate-limit sleep 은 config.data.pykrx_rate_limit_sec 에서 읽는다."""
from __future__ import annotations

import time
from datetime import datetime, timedelta

import pandas as pd
from pykrx import stock

from src import config


def _sleep() -> None:
    time.sleep(config.get("data.pykrx_rate_limit_sec", 0.3))


def get_stock_name(ticker: str) -> str:
    """종목코드 → 종목명. 없으면 ValueError."""
    _sleep()
    name = stock.get_market_ticker_name(ticker)
    if not name or (isinstance(name, str) and not name.strip()):
        raise ValueError(f"종목코드 '{ticker}'를 찾을 수 없습니다.")
    return name


def get_latest_close(ticker: str) -> tuple[float, str]:
    """최근 거래일 종가 반환: (종가, 'YYYY-MM-DD').

    주말·공휴일 대응을 위해 config.data.latest_close_lookback_days 만큼 룩백.
    """
    _sleep()
    lookback = int(config.get("data.latest_close_lookback_days", 10))
    today = datetime.now()
    start = (today - timedelta(days=lookback)).strftime("%Y%m%d")
    end = today.strftime("%Y%m%d")

    df = stock.get_market_ohlcv_by_date(start, end, ticker)
    if df is None or df.empty:
        raise ValueError(f"가격 데이터 없음: {ticker} ({start}~{end})")

    last_row = df.iloc[-1]
    last_date = df.index[-1]
    date_str = last_date.strftime("%Y-%m-%d") if hasattr(last_date, "strftime") else str(last_date)
    return float(last_row["종가"]), date_str


def get_latest_ohlcv(ticker: str) -> dict | None:
    """최근 거래일 OHLCV 1개를 dict 로 반환. 없으면 None.

    반환 키: date(datetime.date), open, high, low, close, volume
    """
    _sleep()
    lookback = int(config.get("data.latest_close_lookback_days", 10))
    today = datetime.now()
    start = (today - timedelta(days=lookback)).strftime("%Y%m%d")
    end = today.strftime("%Y%m%d")

    df = stock.get_market_ohlcv_by_date(start, end, ticker)
    if df is None or df.empty:
        return None

    last = df.iloc[-1]
    idx = df.index[-1]
    d = idx.date() if hasattr(idx, "date") else idx

    def _get(col: str):
        return last[col] if col in df.columns else None

    return {
        "date": d,
        "open": float(_get("시가")) if _get("시가") is not None else None,
        "high": float(_get("고가")) if _get("고가") is not None else None,
        "low": float(_get("저가")) if _get("저가") is not None else None,
        "close": float(last["종가"]),
        "volume": int(_get("거래량")) if _get("거래량") is not None else None,
    }


def get_ohlcv(ticker: str, start: str, end: str) -> pd.DataFrame:
    """OHLCV DataFrame. start/end: 'YYYYMMDD' 문자열.

    컬럼명은 영문으로 정규화: open/high/low/close/volume.
    index는 거래일 Timestamp.
    """
    _sleep()
    df = stock.get_market_ohlcv_by_date(start, end, ticker)
    if df is None or df.empty:
        return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])

    df = df.rename(
        columns={
            "시가": "open",
            "고가": "high",
            "저가": "low",
            "종가": "close",
            "거래량": "volume",
        }
    )
    keep = [c for c in ["open", "high", "low", "close", "volume"] if c in df.columns]
    return df[keep]
