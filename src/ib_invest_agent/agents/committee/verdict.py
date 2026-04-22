"""Tier 4 — Committee Verdict Aggregator.

Collects 3 votes (bull, bear, neutral) and determines the final verdict
using majority voting rules from committee_prompts.yaml.
"""

import asyncio
import time

from ib_invest_agent.agents.committee import bear, bull, neutral
from ib_invest_agent.models.analysis import AnalysisResult
from ib_invest_agent.models.committee import CommitteeVerdict, CommitteeVote, VoteResult
from ib_invest_agent.utils.logger import get_logger

log = get_logger(__name__)

# Thresholds (mirror agent_config.yaml)
STRONG_BUY_MIN_CONFIDENCE = 0.7
SELL_MIN_VOTES = 2


async def run(
    analysis: AnalysisResult,
    macro_context: dict | None = None,
) -> CommitteeVerdict:
    """Run all 3 committee members in parallel and aggregate their votes.

    Returns CommitteeVerdict with final verdict, confidence level, and dissent.
    """
    start = time.monotonic()
    log.info("agent.start", agent="committee.verdict", ticker=analysis.ticker)

    # 3 independent LLM calls in parallel
    bull_vote, bear_vote, neutral_vote = await asyncio.gather(
        bull.run(analysis, macro_context),
        bear.run(analysis, macro_context),
        neutral.run(analysis, macro_context),
    )

    votes = [bull_vote, bear_vote, neutral_vote]
    verdict = _aggregate(analysis.ticker, votes)

    elapsed = int((time.monotonic() - start) * 1000)
    log.info(
        "vote.result",
        ticker=analysis.ticker,
        result=verdict.vote_result.model_dump(),
        final=verdict.final_verdict,
        confidence=verdict.confidence,
        duration_ms=elapsed,
    )
    return verdict


def _aggregate(ticker: str, votes: list[CommitteeVote]) -> CommitteeVerdict:
    """Apply majority-voting rules to 3 votes."""
    # Bucket each vote into BUY / SELL / HOLD
    counts: dict[str, int] = {"BUY": 0, "HOLD": 0, "SELL": 0}
    buckets: dict[str, list[CommitteeVote]] = {"BUY": [], "HOLD": [], "SELL": []}

    for v in votes:
        if v.verdict in ("BUY", "ADD", "STRONG_BUY"):
            counts["BUY"] += 1
            buckets["BUY"].append(v)
        elif v.verdict in ("SELL", "TRIM", "STRONG_SELL"):
            counts["SELL"] += 1
            buckets["SELL"].append(v)
        else:
            counts["HOLD"] += 1
            buckets["HOLD"].append(v)

    vote_result = VoteResult(buy=counts["BUY"], hold=counts["HOLD"], sell=counts["SELL"])
    total = sum(counts.values())
    top_direction = max(counts, key=lambda k: counts[k])

    # Confidence level
    if counts[top_direction] == total:
        confidence_level = "HIGH"
    elif counts[top_direction] >= 2:
        confidence_level = "MEDIUM"
    else:
        confidence_level = "LOW"

    # Final verdict
    if confidence_level == "LOW":
        # Split vote → HOLD
        final = "HOLD"
    elif top_direction == "SELL" and counts["SELL"] < SELL_MIN_VOTES:
        final = "HOLD"
    elif top_direction == "BUY":
        avg_conf = sum(v.confidence for v in buckets["BUY"]) / len(buckets["BUY"])
        if confidence_level == "HIGH" and avg_conf >= STRONG_BUY_MIN_CONFIDENCE:
            final = "STRONG_BUY"
        else:
            final = "BUY"
    elif top_direction == "SELL":
        final = "SELL"
    else:
        final = "HOLD"

    # Majority reasoning (from the winning side's votes)
    majority_votes = buckets.get(top_direction, [])
    majority_reasoning = " / ".join(v.reasoning for v in majority_votes if v.reasoning) or "Committee consensus."

    # Dissenting opinion (if not unanimous)
    dissenting: dict | None = None
    if confidence_level != "HIGH":
        dissenting_votes = [v for v in votes if v.verdict not in _direction_verdicts(top_direction)]
        if dissenting_votes:
            dv = dissenting_votes[0]
            dissenting = {"member": dv.member, "argument": dv.main_risk or dv.reasoning}

    # Consensus target price (average of those who provided one)
    tps = [v.target_price for v in votes if v.target_price]
    consensus_tp = round(sum(tps) / len(tps), 2) if tps else None

    return CommitteeVerdict(
        ticker=ticker,
        final_verdict=final,  # type: ignore[arg-type]
        vote_result=vote_result,
        confidence=confidence_level,  # type: ignore[arg-type]
        majority_reasoning=majority_reasoning,
        dissenting_opinion=dissenting,
        consensus_target_price=consensus_tp,
        needs_more_analysis=(confidence_level == "LOW"),
    )


def _direction_verdicts(direction: str) -> set[str]:
    if direction == "BUY":
        return {"BUY", "ADD", "STRONG_BUY"}
    if direction == "SELL":
        return {"SELL", "TRIM", "STRONG_SELL"}
    return {"HOLD"}
