"""Market data models."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel


class StandardOHLCV(BaseModel):
    ticker: str
    market: Literal["KR", "US"]
    currency: Literal["KRW", "USD"]
    date: date
    open: float
    high: float
    low: float
    close: float
    volume: int
    market_cap: float | None = None


class MarketIndex(BaseModel):
    market_id: str                      # 'KOSPI', 'KOSDAQ', 'S&P500', 'NASDAQ'
    close: float
    change_pct: float
    volume_vs_avg: float | None = None  # ratio vs 20-day average
    vix_or_vkospi: float | None = None


class MacroSnapshot(BaseModel):
    kr_rate: float | None = None        # 한국 기준금리 (%)
    us_rate: float | None = None        # Fed funds rate (%)
    usd_krw: float | None = None        # 환율
    kr_cpi_yoy: float | None = None
    us_cpi_yoy: float | None = None


class Anomaly(BaseModel):
    ticker: str
    name: str
    market: Literal["KR", "US"]
    signal: Literal["volume_spike", "gap_up", "gap_down", "unusual_activity", "news_spike"]
    detail: str
    detected_at: datetime | None = None


class MarketEnvironment(BaseModel):
    scan_date: date
    markets: dict[str, MarketIndex]     # keyed by market_id
    macro_snapshot: MacroSnapshot
    sector_heatmap: dict[str, dict[str, float]]  # {"KR": {"반도체": 2.1, ...}, "US": {...}}
    anomalies: list[Anomaly] = []
    foreign_flow_kr: dict | None = None  # 외국인/기관 순매수 (KR only)
