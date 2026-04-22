"""Portfolio data models."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class Holding(BaseModel):
    ticker: str
    name: str
    market: Literal["KR", "US"]
    sector: str | None = None
    qty: int = Field(gt=0)
    avg_price: float = Field(gt=0)
    currency: Literal["KRW", "USD"]
    current_price: float | None = None
    pnl_pct: float | None = None
    weight: float | None = None         # portfolio weight (0.0 - 1.0)
    holding_days: int | None = None
    acquired_date: date | None = None


class CashBalance(BaseModel):
    krw: float = Field(default=0, ge=0)
    usd: float = Field(default=0, ge=0)


class Portfolio(BaseModel):
    user_id: str
    snapshot_date: date
    holdings: list[Holding] = []
    cash: CashBalance = Field(default_factory=CashBalance)
    total_value_krw: float | None = None
    cash_ratio: float | None = None


class TradeRecord(BaseModel):
    user_id: str
    trade_date: datetime
    ticker: str
    market: Literal["KR", "US"]
    direction: Literal["BUY", "SELL", "ADJUST"]
    qty: int = Field(gt=0)
    price: float = Field(gt=0)
    currency: Literal["KRW", "USD"]
    fee: float = Field(default=0, ge=0)
    note: str | None = None
