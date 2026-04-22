"""Per-source API rate limiter.

Simple token-bucket style limiter to prevent hitting API quotas.
Thread-safe for async usage via asyncio.Lock.
"""

import asyncio
import time
from collections import defaultdict
from dataclasses import dataclass, field

from ib_invest_agent.utils.logger import get_logger

log = get_logger(__name__)


@dataclass
class RateLimitConfig:
    calls_per_minute: int
    min_interval_sec: float = 0.0  # minimum gap between calls (some APIs have burst limits)


# Default limits per data source
SOURCE_LIMITS: dict[str, RateLimitConfig] = {
    "alpha_vantage": RateLimitConfig(calls_per_minute=5, min_interval_sec=12.0),  # free tier
    "dart":          RateLimitConfig(calls_per_minute=100),
    "bok":           RateLimitConfig(calls_per_minute=100),
    "fred":          RateLimitConfig(calls_per_minute=120),
    "newsapi":       RateLimitConfig(calls_per_minute=100),
    "finnhub":       RateLimitConfig(calls_per_minute=60),
    "pykrx":         RateLimitConfig(calls_per_minute=300),  # local library, no real limit
    "yfinance":      RateLimitConfig(calls_per_minute=200),
}

_locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
_last_call: dict[str, float] = defaultdict(float)
_call_times: dict[str, list[float]] = defaultdict(list)


async def acquire(source: str) -> None:
    """Wait until a call to `source` is allowed, then proceed.

    Call this before every external API request.
    """
    async with _locks[source]:
        config = SOURCE_LIMITS.get(source, RateLimitConfig(calls_per_minute=60))
        now = time.monotonic()

        # Enforce per-minute quota
        window = 60.0
        cutoff = now - window
        _call_times[source] = [t for t in _call_times[source] if t > cutoff]
        if len(_call_times[source]) >= config.calls_per_minute:
            oldest = _call_times[source][0]
            sleep_for = window - (now - oldest) + 0.1
            log.warning(
                "rate_limiter.throttle",
                source=source,
                sleep_sec=round(sleep_for, 2),
                queue_depth=len(_call_times[source]),
            )
            await asyncio.sleep(sleep_for)

        # Enforce minimum interval
        if config.min_interval_sec > 0:
            elapsed = time.monotonic() - _last_call[source]
            if elapsed < config.min_interval_sec:
                await asyncio.sleep(config.min_interval_sec - elapsed)

        _last_call[source] = time.monotonic()
        _call_times[source].append(_last_call[source])


def reset(source: str | None = None) -> None:
    """Reset rate limit state (for tests)."""
    if source:
        _call_times[source].clear()
        _last_call[source] = 0.0
    else:
        _call_times.clear()
        _last_call.clear()
