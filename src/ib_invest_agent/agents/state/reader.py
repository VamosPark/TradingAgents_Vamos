"""Tier 6 — Portfolio State Reader.

Read-only access to user portfolio from DB.
Enriches holdings with current prices and calculates weights / PnL.
"""

import time
from datetime import datetime

from ib_invest_agent.db import repository as repo
from ib_invest_agent.models.portfolio import Portfolio
from ib_invest_agent.utils.fx import normalize_to_krw
from ib_invest_agent.utils.logger import get_logger

log = get_logger(__name__)


async def run(user_id: str, usd_krw_rate: float = 1350.0) -> Portfolio | None:
    """Load and enrich portfolio from DB.

    Args:
        user_id: The user whose portfolio to load.
        usd_krw_rate: Current USD/KRW exchange rate (from macro agent).

    Returns:
        Portfolio with weights and total_value_krw calculated.
        None if user has no portfolio.
    """
    start = time.monotonic()
    log.info("agent.start", agent="state.reader", user_id=user_id)

    portfolio = repo.get_portfolio(user_id)
    if portfolio is None:
        log.warning("state.reader.no_portfolio", user_id=user_id)
        return None

    # Calculate total value in KRW
    total_krw = normalize_to_krw(portfolio.cash.usd, "USD", usd_krw_rate) + portfolio.cash.krw

    for h in portfolio.holdings:
        price = h.current_price or h.avg_price
        value_krw = normalize_to_krw(price * h.qty, h.currency, usd_krw_rate)
        total_krw += value_krw

    # Assign weights and PnL
    for h in portfolio.holdings:
        price = h.current_price or h.avg_price
        value_krw = normalize_to_krw(price * h.qty, h.currency, usd_krw_rate)
        h.weight = value_krw / total_krw if total_krw > 0 else 0.0
        h.pnl_pct = (price - h.avg_price) / h.avg_price * 100 if h.avg_price > 0 else 0.0

        if h.acquired_date:
            h.holding_days = (datetime.now().date() - h.acquired_date).days

    portfolio.total_value_krw = total_krw
    portfolio.cash_ratio = (
        (normalize_to_krw(portfolio.cash.usd, "USD", usd_krw_rate) + portfolio.cash.krw) / total_krw
        if total_krw > 0 else 1.0
    )

    elapsed = int((time.monotonic() - start) * 1000)
    log.info(
        "agent.complete",
        agent="state.reader",
        user_id=user_id,
        holdings=len(portfolio.holdings),
        total_value_krw=int(portfolio.total_value_krw),
        duration_ms=elapsed,
    )
    return portfolio
