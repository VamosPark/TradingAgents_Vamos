"""KRW <-> USD currency conversion utilities."""

from ib_invest_agent.utils.logger import get_logger

log = get_logger(__name__)


def krw_to_usd(amount_krw: float, rate: float) -> float:
    """Convert KRW to USD using the given exchange rate (USD/KRW)."""
    return amount_krw / rate


def usd_to_krw(amount_usd: float, rate: float) -> float:
    """Convert USD to KRW using the given exchange rate (USD/KRW)."""
    return amount_usd * rate


def normalize_to_krw(amount: float, currency: str, usd_krw_rate: float) -> float:
    """Normalize any amount to KRW for portfolio total calculations."""
    if currency == "KRW":
        return amount
    if currency == "USD":
        return usd_to_krw(amount, usd_krw_rate)
    raise ValueError(f"Unsupported currency: {currency}")
