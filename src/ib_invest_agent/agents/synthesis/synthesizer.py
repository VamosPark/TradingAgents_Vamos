"""Tier 3 — Senior Analyst Synthesizer.

Aggregates Tier 2 scores (quant, qual, technical, sector, sentiment)
into a single CompositeScore, derives preliminary verdict and target prices.

For MVP, tickers without Tier 2 scores fall back to technical + macro only.
Weights are loaded from config/agent_config.yaml.
"""

import time
from pathlib import Path

import yaml

from ib_invest_agent.models.analysis import AnalysisResult, CompositeScore
from ib_invest_agent.models.market import MacroSnapshot, StandardOHLCV
from ib_invest_agent.models.portfolio import Holding
from ib_invest_agent.utils.logger import get_logger

log = get_logger(__name__)

_CONFIG_PATH = Path(__file__).parents[5] / "config" / "agent_config.yaml"
_weights: dict | None = None


def _get_weights() -> dict:
    global _weights
    if _weights is None:
        with open(_CONFIG_PATH) as f:
            cfg = yaml.safe_load(f)
        _weights = cfg.get("deep_analysis", {})
    return _weights


# ─────────────────────────────────────────────
# Score normalization helpers
# ─────────────────────────────────────────────

def _clamp(v: float | None, lo: float = -1.0, hi: float = 1.0) -> float:
    """Clamp score to [-1, 1]. None → 0 (neutral)."""
    if v is None:
        return 0.0
    return max(lo, min(hi, v))


def _momentum_score(ohlcv_df) -> float:
    """Quick technical momentum score from OHLCV DataFrame.

    Uses price change over 20 days. Range: -1.0 to +1.0.
    """
    if ohlcv_df is None or len(ohlcv_df) < 21:
        return 0.0
    close_col = "종가" if "종가" in ohlcv_df.columns else "Close"
    if close_col not in ohlcv_df.columns:
        return 0.0
    pct = (ohlcv_df[close_col].iloc[-1] - ohlcv_df[close_col].iloc[-21]) / ohlcv_df[close_col].iloc[-21]
    # Scale: ±20% → ±1.0
    return max(-1.0, min(1.0, pct / 0.20))


def _macro_impact(macro: MacroSnapshot | None, market: str) -> float:
    """Estimate macro headwind/tailwind. Range: -1.0 to +1.0.

    Simple heuristic: high rates → negative for equities.
    """
    if macro is None:
        return 0.0
    if market == "KR":
        rate = macro.kr_rate or 3.0
        # 3% → 0.0, 5%+ → -1.0, 1% → +0.5
        return max(-1.0, min(1.0, (3.0 - rate) / 2.0))
    rate = macro.us_rate or 4.5
    return max(-1.0, min(1.0, (3.0 - rate) / 2.0))


# ─────────────────────────────────────────────
# Target price estimation
# ─────────────────────────────────────────────

def _estimate_targets(current_price: float, composite: float) -> tuple[float, float, float]:
    """Estimate bull / base / bear target prices from current price + composite score.

    Very simplified for MVP — production version uses DCF + multiple analysis.
    composite: -1.0 (strong sell) to +1.0 (strong buy)
    """
    # Base case: composite drives expected return
    base_return = composite * 0.15  # max ±15% from score alone
    bull_return = base_return + 0.10  # bull adds 10% upside
    bear_return = base_return - 0.10  # bear subtracts 10%

    return (
        round(current_price * (1 + bull_return), 2),
        round(current_price * (1 + base_return), 2),
        round(current_price * (1 + bear_return), 2),
    )


# ─────────────────────────────────────────────
# Verdict mapping
# ─────────────────────────────────────────────

def _score_to_verdict(score: float) -> str:
    if score >= 0.6:
        return "STRONG_BUY"
    if score >= 0.25:
        return "BUY"
    if score >= -0.25:
        return "HOLD"
    if score >= -0.6:
        return "SELL"
    return "STRONG_SELL"


# ─────────────────────────────────────────────
# Main entry point
# ─────────────────────────────────────────────

async def run(
    ticker: str,
    market: str,
    analysis_type: str,
    ohlcv: StandardOHLCV | None,
    ohlcv_df=None,  # pd.DataFrame
    macro: MacroSnapshot | None = None,
    holding: Holding | None = None,
    # Tier 2 scores (optional — will be filled by analysis agents in Phase 2)
    quant_score: float | None = None,
    qual_score: float | None = None,
    technical_score: float | None = None,
    sector_score: float | None = None,
    sentiment_score: float | None = None,
) -> AnalysisResult:
    """Synthesize all available scores into AnalysisResult.

    MVP: uses momentum + macro when Tier 2 scores are not available.
    """
    start = time.monotonic()
    log.info("agent.start", agent="synthesis.synthesizer", ticker=ticker, market=market)

    weights = _get_weights()

    # Fill in missing Tier 2 scores with MVP proxies
    tech = technical_score if technical_score is not None else _momentum_score(ohlcv_df)
    macro_impact = _macro_impact(macro, market)

    composite_scores = CompositeScore(
        quant_score=_clamp(quant_score),
        qual_score=_clamp(qual_score),
        technical_score=_clamp(tech),
        sector_score=_clamp(sector_score),
        sentiment_score=_clamp(sentiment_score),
        macro_impact=_clamp(macro_impact),
        portfolio_fit=None,
    )

    # Weighted total
    w = weights
    total = (
        _clamp(quant_score) * w.get("quant_weight", 0.25) +
        _clamp(qual_score) * w.get("qual_weight", 0.20) +
        _clamp(tech) * w.get("technical_weight", 0.15) +
        _clamp(sector_score) * w.get("sector_weight", 0.15) +
        _clamp(sentiment_score) * w.get("sentiment_weight", 0.10) +
        _clamp(macro_impact) * w.get("macro_impact_weight", 0.10)
    )
    composite_scores.weighted_total = round(total, 4)

    # Fair value / target prices
    current_price = ohlcv.close if ohlcv else (holding.current_price or holding.avg_price if holding else 0.0)
    bull_tp, base_tp, bear_tp = _estimate_targets(current_price, total) if current_price > 0 else (None, None, None)

    result = AnalysisResult(
        ticker=ticker,
        market=market,  # type: ignore[arg-type]
        analysis_type=analysis_type,  # type: ignore[arg-type]
        composite_score=composite_scores,
        preliminary_verdict=_score_to_verdict(total),  # type: ignore[arg-type]
        fair_value=base_tp,
        target_price_bull=bull_tp,
        target_price_base=base_tp,
        target_price_bear=bear_tp,
    )

    elapsed = int((time.monotonic() - start) * 1000)
    log.info(
        "agent.complete",
        agent="synthesis.synthesizer",
        ticker=ticker,
        weighted_total=total,
        verdict=result.preliminary_verdict,
        duration_ms=elapsed,
    )
    return result
