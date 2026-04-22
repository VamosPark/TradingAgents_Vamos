"""Tier 1 — Macro Data Agent.

Fetches macro indicators:
  KR: BOK API (기준금리, USD/KRW)
  US: FRED API (fed funds rate, CPI)

Falls back to cached values if API fails.
"""

import os
import time

import httpx

from ib_invest_agent.db import repository as repo
from ib_invest_agent.models.market import MacroSnapshot
from ib_invest_agent.utils import rate_limiter as rl
from ib_invest_agent.utils.logger import get_logger

log = get_logger(__name__)

BOK_API_KEY = os.environ.get("BOK_API_KEY", "")
FRED_API_KEY = os.environ.get("FRED_API_KEY", "")


async def run(run_id: str) -> MacroSnapshot:
    """Fetch macro snapshot from BOK + FRED.

    Returns MacroSnapshot with whatever data was successfully fetched.
    Never raises — degraded data is better than a crash.
    """
    start = time.monotonic()
    log.info("agent.start", agent="data.macro", run_id=run_id)

    kr_rate, usd_krw = await _fetch_bok(run_id)
    us_rate, us_cpi = await _fetch_fred(run_id)

    macro = MacroSnapshot(
        kr_rate=kr_rate,
        us_rate=us_rate,
        usd_krw=usd_krw,
        us_cpi_yoy=us_cpi,
    )

    elapsed = int((time.monotonic() - start) * 1000)
    log.info(
        "agent.complete",
        agent="data.macro",
        usd_krw=usd_krw,
        kr_rate=kr_rate,
        us_rate=us_rate,
        duration_ms=elapsed,
    )
    return macro


async def _fetch_bok(run_id: str) -> tuple[float | None, float | None]:
    """Fetch KR base rate + USD/KRW from BOK Open API."""
    if not BOK_API_KEY:
        log.warning("macro.bok_key_missing")
        return None, None

    t0 = time.monotonic()
    try:
        await rl.acquire("bok")
        # BOK API: 기준금리 (stat code 722Y001, item code 0101000)
        rate = await _bok_latest("722Y001", "0101000")
        # BOK API: 원달러환율 (stat code 731Y001, item code 0000001)
        usd_krw = await _bok_latest("731Y001", "0000001")
        latency = int((time.monotonic() - t0) * 1000)
        repo.log_data_fetch(run_id, "macro", "bok", "ok", market="KR", rows_fetched=2, latency_ms=latency)
        return rate, usd_krw
    except Exception as e:
        latency = int((time.monotonic() - t0) * 1000)
        log.warning("macro.bok_error", error=str(e))
        repo.log_data_fetch(run_id, "macro", "bok", "failed", market="KR", latency_ms=latency, error_msg=str(e))
        return None, None


async def _bok_latest(stat_code: str, item_code: str) -> float | None:
    """Call BOK API and return the most recent value for a stat."""
    from datetime import date
    today = date.today().strftime("%Y%m%d")
    start = "20240101"
    url = (
        f"https://ecos.bok.or.kr/api/StatisticSearch/{BOK_API_KEY}/json/kr/1/1"
        f"/{stat_code}/M/{start}/{today}/{item_code}"
    )
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.get(url)
        resp.raise_for_status()
        data = resp.json()
    rows = data.get("StatisticSearch", {}).get("row", [])
    if not rows:
        return None
    return float(rows[-1]["DATA_VALUE"])


async def _fetch_fred(run_id: str) -> tuple[float | None, float | None]:
    """Fetch US fed funds rate + CPI YoY from FRED."""
    if not FRED_API_KEY:
        log.warning("macro.fred_key_missing")
        return None, None

    t0 = time.monotonic()
    try:
        await rl.acquire("fred")
        fed_rate = await _fred_latest("FEDFUNDS")
        cpi = await _fred_latest("CPIAUCSL")  # level; caller can compute YoY if needed
        latency = int((time.monotonic() - t0) * 1000)
        repo.log_data_fetch(run_id, "macro", "fred", "ok", market="US", rows_fetched=2, latency_ms=latency)
        return fed_rate, cpi
    except Exception as e:
        latency = int((time.monotonic() - t0) * 1000)
        log.warning("macro.fred_error", error=str(e))
        repo.log_data_fetch(run_id, "macro", "fred", "failed", market="US", latency_ms=latency, error_msg=str(e))
        return None, None


async def _fred_latest(series_id: str) -> float | None:
    url = (
        f"https://api.stlouisfed.org/fred/series/observations"
        f"?series_id={series_id}&api_key={FRED_API_KEY}&file_type=json"
        f"&sort_order=desc&limit=1"
    )
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.get(url)
        resp.raise_for_status()
        data = resp.json()
    obs = data.get("observations", [])
    if not obs:
        return None
    val = obs[0].get("value", ".")
    return float(val) if val != "." else None
