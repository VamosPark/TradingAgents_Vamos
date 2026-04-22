"""Analysis result models."""

from typing import Literal

from pydantic import BaseModel


class CompositeScore(BaseModel):
    quant_score: float | None = None
    qual_score: float | None = None
    technical_score: float | None = None
    sector_score: float | None = None
    sentiment_score: float | None = None
    macro_impact: float | None = None
    market_environment: float | None = None
    portfolio_fit: float | None = None
    weighted_total: float | None = None


class AnalysisResult(BaseModel):
    ticker: str
    market: Literal["KR", "US"]
    analysis_type: Literal["portfolio", "anomaly"]
    composite_score: CompositeScore | None = None
    preliminary_verdict: Literal["STRONG_BUY", "BUY", "HOLD", "SELL", "STRONG_SELL"] | None = None
    fair_value: float | None = None
    target_price_bull: float | None = None
    target_price_base: float | None = None
    target_price_bear: float | None = None
    key_risks: list[str] = []
    key_catalysts: list[str] = []
