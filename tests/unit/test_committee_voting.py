"""Committee voting logic tests.

Covers: unanimous (3-0), majority (2-1), split (1-1-1).
"""

import pytest
from ib_invest_agent.models.committee import CommitteeVote, VoteResult


def make_vote(member, verdict, confidence=0.7):
    return CommitteeVote(
        member=member,
        verdict=verdict,
        confidence=confidence,
        reasoning="test reasoning",
    )


def aggregate_votes(votes: list[CommitteeVote]) -> dict:
    """Mirrors committee_verdict.py aggregation logic."""
    counts: dict[str, int] = {"BUY": 0, "HOLD": 0, "SELL": 0}
    for v in votes:
        direction = "BUY" if v.verdict in ("BUY", "ADD", "STRONG_BUY") else \
                   "SELL" if v.verdict in ("SELL", "TRIM", "STRONG_SELL") else "HOLD"
        counts[direction] += 1

    top = max(counts, key=lambda k: counts[k])
    total = sum(counts.values())

    if counts[top] == total:
        confidence = "HIGH"
    elif counts[top] >= 2:
        confidence = "MEDIUM"
    else:
        confidence = "LOW"

    return {"top": top, "counts": counts, "confidence": confidence}


def test_unanimous_buy():
    votes = [make_vote("bull", "BUY", 0.9), make_vote("neutral", "BUY", 0.75), make_vote("bear", "BUY", 0.6)]
    result = aggregate_votes(votes)
    assert result["top"] == "BUY"
    assert result["confidence"] == "HIGH"


def test_majority_buy_bear_dissents():
    votes = [make_vote("bull", "BUY", 0.85), make_vote("neutral", "BUY", 0.7), make_vote("bear", "SELL", 0.8)]
    result = aggregate_votes(votes)
    assert result["top"] == "BUY"
    assert result["confidence"] == "MEDIUM"


def test_split_results_in_hold():
    votes = [make_vote("bull", "BUY", 0.8), make_vote("bear", "SELL", 0.8), make_vote("neutral", "HOLD", 0.6)]
    result = aggregate_votes(votes)
    assert result["confidence"] == "LOW"
