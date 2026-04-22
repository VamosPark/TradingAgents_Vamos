"""Tier 4 — Neutral committee member (balanced, evidence-based)."""

from ib_invest_agent.agents.committee._member import run_member
from ib_invest_agent.models.analysis import AnalysisResult
from ib_invest_agent.models.committee import CommitteeVote


async def run(analysis: AnalysisResult, macro_context: dict | None = None) -> CommitteeVote:
    """Run the Neutral member's vote. Includes bull_bear_comparison field."""
    return await run_member("neutral", analysis, macro_context, temperature=0.3)
