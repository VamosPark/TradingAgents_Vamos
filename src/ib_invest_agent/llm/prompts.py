"""Prompt builder — loads prompts from config/committee_prompts.yaml."""

from functools import lru_cache
from pathlib import Path

import yaml


@lru_cache(maxsize=1)
def _load_committee_prompts() -> dict:
    path = Path(__file__).parent.parent.parent.parent / "config" / "committee_prompts.yaml"
    with open(path) as f:
        return yaml.safe_load(f)


def build_committee_system_prompt(member: str) -> str:
    """Build full system prompt for a committee member (bull / bear / neutral)."""
    prompts = _load_committee_prompts()
    base = prompts["system_base"]
    member_config = prompts[member]
    return f"{base}\n\n{member_config['bias']}"


def build_analysis_prompt(analysis_data: dict, ticker: str) -> str:
    """Build the user-turn prompt containing synthesis data for committee review."""
    return (
        f"Please evaluate the following investment analysis for {ticker} "
        f"and provide your recommendation.\n\n"
        f"Analysis data:\n{yaml.dump(analysis_data, allow_unicode=True, default_flow_style=False)}"
    )
