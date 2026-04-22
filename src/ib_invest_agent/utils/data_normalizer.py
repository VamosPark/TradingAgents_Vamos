"""Market data normalization utilities.

Converts raw data from pykrx / yfinance into StandardOHLCV models.
"""

from datetime import date

import pandas as pd

from ib_invest_agent.models.market import StandardOHLCV
from ib_invest_agent.utils.logger import get_logger

log = get_logger(__name__)


def normalize_pykrx(df: pd.DataFrame, ticker: str, data_date: date) -> StandardOHLCV | None:
    """Convert a single pykrx OHLCV row to StandardOHLCV.

    pykrx columns (after get_market_ohlcv): 시가 고가 저가 종가 거래량 거래대금 상장주식수
    """
    if df.empty:
        log.warning("data_normalizer.empty", source="pykrx", ticker=ticker)
        return None

    # pykrx returns date-indexed DataFrame; take the most recent row
    row = df.iloc[-1]
    try:
        return StandardOHLCV(
            ticker=ticker,
            market="KR",
            currency="KRW",
            date=data_date,
            open=float(row.get("시가", row.get("Open", 0))),
            high=float(row.get("고가", row.get("High", 0))),
            low=float(row.get("저가", row.get("Low", 0))),
            close=float(row.get("종가", row.get("Close", 0))),
            volume=int(row.get("거래량", row.get("Volume", 0))),
            market_cap=float(row.get("시가총액", 0)) or None,
        )
    except Exception as e:
        log.warning("data_normalizer.parse_error", source="pykrx", ticker=ticker, error=str(e))
        return None


def normalize_yfinance(df: pd.DataFrame, ticker: str, data_date: date) -> StandardOHLCV | None:
    """Convert a single yfinance OHLCV row to StandardOHLCV.

    yfinance columns: Open High Low Close Volume (Adj Close)
    """
    if df.empty:
        log.warning("data_normalizer.empty", source="yfinance", ticker=ticker)
        return None

    row = df.iloc[-1]
    try:
        return StandardOHLCV(
            ticker=ticker,
            market="US",
            currency="USD",
            date=data_date,
            open=float(row["Open"]),
            high=float(row["High"]),
            low=float(row["Low"]),
            close=float(row.get("Close", row.get("Adj Close", 0))),
            volume=int(row["Volume"]),
        )
    except Exception as e:
        log.warning("data_normalizer.parse_error", source="yfinance", ticker=ticker, error=str(e))
        return None


def calc_volume_ratio(df: pd.DataFrame, window: int = 20) -> float | None:
    """Compute today's volume vs N-day average (for anomaly detection).

    Returns ratio (e.g., 3.0 means 3x average). Returns None if not enough data.
    """
    col = "거래량" if "거래량" in df.columns else "Volume"
    if col not in df.columns or len(df) < window + 1:
        return None
    avg = df[col].iloc[-(window + 1):-1].mean()
    if avg == 0:
        return None
    today_vol = float(df[col].iloc[-1])
    return today_vol / avg


def calc_gap_pct(df: pd.DataFrame) -> float | None:
    """Compute today's open gap vs yesterday's close (%).

    Positive = gap up, negative = gap down.
    """
    open_col = "시가" if "시가" in df.columns else "Open"
    close_col = "종가" if "종가" in df.columns else "Close"
    if len(df) < 2:
        return None
    prev_close = float(df[close_col].iloc[-2])
    today_open = float(df[open_col].iloc[-1])
    if prev_close == 0:
        return None
    return (today_open - prev_close) / prev_close * 100
