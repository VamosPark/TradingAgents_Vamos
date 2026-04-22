"""Tier 4 — Bull committee member (optimistic bias 1.7x)."""

from ib_invest_agent.agents.committee._member import run_member
from ib_invest_agent.models.analysis import AnalysisResult
from ib_invest_agent.models.committee import CommitteeVote


async def run(analysis: AnalysisResult, macro_context: dict | None = None) -> CommitteeVote:
    """Run the Bull member's vote. Weights positive signals 1.7x."""
    return await run_member("bull", analysis, macro_context, temperature=0.3)
