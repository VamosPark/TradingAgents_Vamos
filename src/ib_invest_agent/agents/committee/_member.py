"""Shared committee member logic.

All three committee members (bull, bear, neutral) delegate here.
"""

import json
import time

from ib_invest_agent.llm import client as llm
from ib_invest_agent.llm.prompts import build_analysis_prompt, build_committee_system_prompt
from ib_invest_agent.models.analysis import AnalysisResult
from ib_invest_agent.models.committee import CommitteeVote
from ib_invest_agent.utils.logger import get_logger

log = get_logger(__name__)


async def run_member(
    member: str,
    analysis: AnalysisResult,
    macro_context: dict | None = None,
    temperature: float = 0.3,
) -> CommitteeVote:
    """Run one committee member's LLM vote on a ticker analysis.

    Args:
        member: "bull", "bear", or "neutral"
        analysis: Synthesizer output for the ticker
        macro_context: Optional macro data to include in prompt
        temperature: LLM temperature (0.3 for committee members)

    Returns:
        CommitteeVote with verdict, confidence, and reasoning.
    """
    start = time.monotonic()
    log.info("agent.start", agent=f"committee.{member}", ticker=analysis.ticker)

    system_prompt = build_committee_system_prompt(member)

    # Build analysis data dict for the prompt
    analysis_data: dict = {
        "ticker": analysis.ticker,
        "market": analysis.market,
        "preliminary_verdict": analysis.preliminary_verdict,
        "composite_score": analysis.composite_score.model_dump() if analysis.composite_score else {},
        "target_prices": {
            "bull": analysis.target_price_bull,
            "base": analysis.target_price_base,
            "bear": analysis.target_price_bear,
        },
        "key_risks": analysis.key_risks,
        "key_catalysts": analysis.key_catalysts,
    }
    if macro_context:
        analysis_data["macro_context"] = macro_context

    user_prompt = build_analysis_prompt(analysis_data, analysis.ticker)

    raw = llm.chat(
        prompt=user_prompt,
        system=system_prompt,
        temperature=temperature,
        json_mode=True,
        agent_name=f"committee.{member}",
    )

    vote = _parse_vote(member, raw, analysis.ticker)

    elapsed = int((time.monotonic() - start) * 1000)
    log.info(
        "vote.cast",
        member=member,
        ticker=analysis.ticker,
        verdict=vote.verdict,
        confidence=vote.confidence,
        duration_ms=elapsed,
    )
    return vote


def _parse_vote(member: str, raw: str, ticker: str) -> CommitteeVote:
    """Parse LLM JSON output into CommitteeVote. Fallback to HOLD on parse error."""
    try:
        data = json.loads(raw)
        return CommitteeVote(
            member=member,  # type: ignore[arg-type]
            verdict=data.get("verdict", "HOLD"),
            confidence=float(data.get("confidence", 0.5)),
            target_price=data.get("target_price"),
            reasoning=data.get("reasoning", ""),
            key_arguments=data.get("key_arguments", []),
            main_risk=data.get("main_risk"),
            bull_bear_comparison=data.get("bull_bear_comparison"),
        )
    except (json.JSONDecodeError, KeyError, ValueError) as e:
        log.warning("committee.parse_error", member=member, ticker=ticker, error=str(e))
        return CommitteeVote(
            member=member,  # type: ignore[arg-type]
            verdict="HOLD",
            confidence=0.5,
            reasoning="Parse error — defaulting to HOLD",
        )
