"""Tier 6 — Portfolio State Updater.

Applies user-triggered trade actions to the DB.
ONLY called on explicit user action — never automatically.
"""

import time
from datetime import datetime

from ib_invest_agent.db import repository as repo
from ib_invest_agent.models.portfolio import Portfolio, TradeRecord
from ib_invest_agent.utils.logger import get_logger

log = get_logger(__name__)


async def run(
    user_id: str,
    ticker: str,
    market: str,
    direction: str,
    qty: int,
    price: float,
    currency: str,
    fee: float = 0.0,
    note: str | None = None,
) -> dict:
    """Apply a trade to the portfolio.

    Returns a summary dict with before/after portfolio snapshots.
    Raises ValueError on invalid input.
    """
    start = time.monotonic()
    log.info(
        "agent.start",
        agent="state.updater",
        user_id=user_id,
        ticker=ticker,
        direction=direction,
        qty=qty,
        price=price,
    )

    # Validate
    if direction not in ("BUY", "SELL", "ADJUST"):
        raise ValueError(f"Invalid direction: {direction}")
    if qty <= 0:
        raise ValueError(f"qty must be positive, got {qty}")
    if price <= 0:
        raise ValueError(f"price must be positive, got {price}")

    # Snapshot before
    portfolio_before = repo.get_portfolio(user_id)
    before_dict = portfolio_before.model_dump() if portfolio_before else {}

    trade = TradeRecord(
        user_id=user_id,
        trade_date=datetime.now(),
        ticker=ticker,
        market=market,  # type: ignore[arg-type]
        direction=direction,  # type: ignore[arg-type]
        qty=qty,
        price=price,
        currency=currency,  # type: ignore[arg-type]
        fee=fee,
        note=note,
    )

    repo.apply_trade(trade, before_dict, {})  # after snapshot built inside repo

    # Reload for after snapshot
    portfolio_after = repo.get_portfolio(user_id)
    after_dict = portfolio_after.model_dump() if portfolio_after else {}

    elapsed = int((time.monotonic() - start) * 1000)
    log.info(
        "agent.complete",
        agent="state.updater",
        user_id=user_id,
        ticker=ticker,
        direction=direction,
        duration_ms=elapsed,
    )

    return {
        "trade": trade.model_dump(),
        "portfolio_before": before_dict,
        "portfolio_after": after_dict,
    }
