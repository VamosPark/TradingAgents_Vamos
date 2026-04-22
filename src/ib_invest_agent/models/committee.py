"""Investment Committee data models."""

from typing import Literal

from pydantic import BaseModel, Field


class CommitteeVote(BaseModel):
    member: Literal["bull", "bear", "neutral"]
    verdict: Literal["BUY", "HOLD", "SELL", "ADD", "TRIM"]
    confidence: float = Field(ge=0.0, le=1.0)
    target_price: float | None = None
    reasoning: str
    key_arguments: list[str] = []
    main_risk: str | None = None
    # neutral only
    bull_bear_comparison: dict | None = None


class VoteResult(BaseModel):
    buy: int = 0
    hold: int = 0
    sell: int = 0


class CommitteeVerdict(BaseModel):
    ticker: str
    final_verdict: Literal["STRONG_BUY", "BUY", "HOLD", "SELL", "STRONG_SELL", "ADD", "TRIM"]
    vote_result: VoteResult
    confidence: Literal["HIGH", "MEDIUM", "LOW"]
    majority_reasoning: str
    dissenting_opinion: dict | None = None   # {member, argument}
    consensus_target_price: float | None = None
    action_summary: dict | None = None       # {ticker, current_weight, recommended_action, ...}
    needs_more_analysis: bool = False
