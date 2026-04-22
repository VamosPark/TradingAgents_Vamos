"""Tier 1 — Market Data Agent.

Fetches OHLCV data for KR (pykrx) and US (yfinance) tickers.
Detects anomalies (volume spike, gap move) for the light scan.
Writes results to market_data_cache and data_collection_log.
"""

import time
from datetime import date, timedelta

import pandas as pd

from ib_invest_agent.db import repository as repo
from ib_invest_agent.models.market import Anomaly, MarketIndex, StandardOHLCV
from ib_invest_agent.utils import data_normalizer as norm
from ib_invest_agent.utils import rate_limiter as rl
from ib_invest_agent.utils.logger import get_logger

log = get_logger(__name__)

# Anomaly detection thresholds (can be overridden via config)
VOLUME_SPIKE_RATIO = 2.5   # x times 20-day average volume
GAP_PCT_THRESHOLD = 3.0    # % gap open vs prev close

# Default markets for light scan
KR_INDEX_TICKERS = {"KOSPI": "코스피", "KOSDAQ": "코스닥"}
US_INDEX_TICKERS = {"S&P500": "^GSPC", "NASDAQ": "^IXIC"}


# ─────────────────────────────────────────────
# Light scan — market indexes
# ─────────────────────────────────────────────

async def fetch_market_indexes(run_id: str) -> dict[str, MarketIndex]:
    """Fetch today's index data for all 4 markets."""
    indexes: dict[str, MarketIndex] = {}

    # KR indexes via pykrx
    for name in KR_INDEX_TICKERS:
        index = await _fetch_kr_index(run_id, name)
        if index:
            indexes[name] = index

    # US indexes via yfinance
    for name, symbol in US_INDEX_TICKERS.items():
        index = await _fetch_us_index(run_id, name, symbol)
        if index:
            indexes[name] = index

    return indexes


async def _fetch_kr_index(run_id: str, index_name: str) -> MarketIndex | None:
    import asyncio
    t0 = time.monotonic()
    try:
        await rl.acquire("pykrx")
        from pykrx import stock  # type: ignore[import]
        today = date.today().strftime("%Y%m%d")
        start = (date.today() - timedelta(days=5)).strftime("%Y%m%d")

        # Run sync pykrx call in thread to avoid blocking event loop
        df = await asyncio.to_thread(stock.get_index_ohlcv_by_date, start, today, "1001" if index_name == "KOSPI" else "2001")
        if df.empty:
            raise ValueError("empty response")

        row = df.iloc[-1]
        latency = int((time.monotonic() - t0) * 1000)
        repo.log_data_fetch(run_id, "index", "pykrx", "ok", ticker=index_name, market="KR", rows_fetched=1, latency_ms=latency)

        return MarketIndex(
            market_id=index_name,
            close=float(row.get("종가", 0)),
            change_pct=float(row.get("등락률", 0)),
            volume_vs_avg=None,
            vix_or_vkospi=None,
        )
    except Exception as e:
        latency = int((time.monotonic() - t0) * 1000)
        log.warning("market_data.kr_index_error", index=index_name, error=str(e))
        repo.log_data_fetch(run_id, "index", "pykrx", "failed", ticker=index_name, market="KR", latency_ms=latency, error_msg=str(e))
        return None


async def _fetch_us_index(run_id: str, name: str, symbol: str) -> MarketIndex | None:
    import asyncio
    t0 = time.monotonic()
    try:
        await rl.acquire("yfinance")
        import yfinance as yf  # type: ignore[import]

        ticker_obj = await asyncio.to_thread(yf.Ticker, symbol)
        hist = await asyncio.to_thread(ticker_obj.history, period="5d")
        if hist.empty:
            raise ValueError("empty response")

        row = hist.iloc[-1]
        prev = hist.iloc[-2] if len(hist) >= 2 else row
        change_pct = (row["Close"] - prev["Close"]) / prev["Close"] * 100 if prev["Close"] != 0 else 0.0

        latency = int((time.monotonic() - t0) * 1000)
        repo.log_data_fetch(run_id, "index", "yfinance", "ok", ticker=name, market="US", rows_fetched=1, latency_ms=latency)

        return MarketIndex(
            market_id=name,
            close=float(row["Close"]),
            change_pct=round(change_pct, 2),
            volume_vs_avg=None,
        )
    except Exception as e:
        latency = int((time.monotonic() - t0) * 1000)
        log.warning("market_data.us_index_error", index=name, error=str(e))
        repo.log_data_fetch(run_id, "index", "yfinance", "failed", ticker=name, market="US", latency_ms=latency, error_msg=str(e))
        return None


# ─────────────────────────────────────────────
# OHLCV fetch for individual tickers
# ─────────────────────────────────────────────

async def fetch_ohlcv(
    run_id: str,
    ticker: str,
    market: str,
    lookback_days: int = 60,
) -> tuple[StandardOHLCV | None, pd.DataFrame]:
    """Fetch OHLCV for one ticker. Returns (latest StandardOHLCV, full DataFrame).

    DataFrame is used downstream for technical analysis (60 days default).
    """
    if market == "KR":
        return await _fetch_kr_ohlcv(run_id, ticker, lookback_days)
    return await _fetch_us_ohlcv(run_id, ticker, lookback_days)


async def _fetch_kr_ohlcv(run_id: str, ticker: str, lookback_days: int) -> tuple[StandardOHLCV | None, pd.DataFrame]:
    import asyncio
    t0 = time.monotonic()
    code = ticker.replace(".KS", "").replace(".KQ", "")  # pykrx uses 6-digit code
    end = date.today().strftime("%Y%m%d")
    start = (date.today() - timedelta(days=lookback_days + 10)).strftime("%Y%m%d")
    try:
        await rl.acquire("pykrx")
        from pykrx import stock  # type: ignore[import]
        df = await asyncio.to_thread(stock.get_market_ohlcv_by_date, start, end, code)
        latency = int((time.monotonic() - t0) * 1000)
        if df.empty:
            raise ValueError("empty response")
        ohlcv = norm.normalize_pykrx(df, ticker, date.today())
        repo.log_data_fetch(run_id, "ohlcv", "pykrx", "ok", ticker=ticker, market="KR", rows_fetched=len(df), latency_ms=latency)
        return ohlcv, df
    except Exception as e:
        latency = int((time.monotonic() - t0) * 1000)
        log.warning("market_data.ohlcv_error", ticker=ticker, source="pykrx", error=str(e))
        repo.log_data_fetch(run_id, "ohlcv", "pykrx", "failed", ticker=ticker, market="KR", latency_ms=latency, error_msg=str(e))
        return None, pd.DataFrame()


async def _fetch_us_ohlcv(run_id: str, ticker: str, lookback_days: int) -> tuple[StandardOHLCV | None, pd.DataFrame]:
    import asyncio
    t0 = time.monotonic()
    try:
        await rl.acquire("yfinance")
        import yfinance as yf  # type: ignore[import]
        t_obj = yf.Ticker(ticker)
        df = await asyncio.to_thread(t_obj.history, period=f"{lookback_days}d")
        latency = int((time.monotonic() - t0) * 1000)
        if df.empty:
            raise ValueError("empty response")
        ohlcv = norm.normalize_yfinance(df, ticker, date.today())
        repo.log_data_fetch(run_id, "ohlcv", "yfinance", "ok", ticker=ticker, market="US", rows_fetched=len(df), latency_ms=latency)
        return ohlcv, df
    except Exception as e:
        latency = int((time.monotonic() - t0) * 1000)
        log.warning("market_data.ohlcv_error", ticker=ticker, source="yfinance", error=str(e))
        repo.log_data_fetch(run_id, "ohlcv", "yfinance", "failed", ticker=ticker, market="US", latency_ms=latency, error_msg=str(e))
        return None, pd.DataFrame()


# ─────────────────────────────────────────────
# Anomaly detection
# ─────────────────────────────────────────────

def detect_anomalies(
    ticker: str,
    name: str,
    market: str,
    df: pd.DataFrame,
    volume_ratio_threshold: float = VOLUME_SPIKE_RATIO,
    gap_threshold_pct: float = GAP_PCT_THRESHOLD,
) -> list[Anomaly]:
    """Detect volume spike and gap anomalies from OHLCV DataFrame."""
    anomalies: list[Anomaly] = []
    if df.empty or len(df) < 5:
        return anomalies

    vol_ratio = norm.calc_volume_ratio(df)
    if vol_ratio and vol_ratio >= volume_ratio_threshold:
        anomalies.append(Anomaly(
            ticker=ticker,
            name=name,
            market=market,  # type: ignore[arg-type]
            signal="volume_spike",
            detail=f"Volume {vol_ratio:.1f}x 20-day average",
        ))
        log.info("anomaly.detected", ticker=ticker, signal="volume_spike", ratio=round(vol_ratio, 2))

    gap_pct = norm.calc_gap_pct(df)
    if gap_pct is not None and abs(gap_pct) >= gap_threshold_pct:
        signal = "gap_up" if gap_pct > 0 else "gap_down"
        anomalies.append(Anomaly(
            ticker=ticker,
            name=name,
            market=market,  # type: ignore[arg-type]
            signal=signal,
            detail=f"Gap {gap_pct:+.2f}% vs prev close",
        ))
        log.info("anomaly.detected", ticker=ticker, signal=signal, gap_pct=round(gap_pct, 2))

    return anomalies


# ─────────────────────────────────────────────
# Main entry point
# ─────────────────────────────────────────────

async def run(
    run_id: str,
    tickers: list[dict],  # [{"ticker": "005930.KS", "name": "삼성전자", "market": "KR"}, ...]
    fetch_indexes: bool = True,
) -> dict:
    """Fetch market data for all given tickers + optionally market indexes.

    Returns:
        {
            "indexes": {market_id: MarketIndex},
            "ohlcv": {ticker: StandardOHLCV},
            "dataframes": {ticker: pd.DataFrame},
            "anomalies": [Anomaly],
        }
    """
    start = time.monotonic()
    log.info("agent.start", agent="data.market_data", tickers=len(tickers), run_id=run_id)

    result: dict = {"indexes": {}, "ohlcv": {}, "dataframes": {}, "anomalies": []}

    if fetch_indexes:
        result["indexes"] = await fetch_market_indexes(run_id)

    import asyncio
    tasks = [fetch_ohlcv(run_id, t["ticker"], t["market"]) for t in tickers]
    ohlcv_results = await asyncio.gather(*tasks, return_exceptions=True)

    for t_info, res in zip(tickers, ohlcv_results):
        ticker = t_info["ticker"]
        if isinstance(res, Exception):
            log.warning("market_data.fetch_failed", ticker=ticker, error=str(res))
            continue
        ohlcv, df = res
        if ohlcv:
            result["ohlcv"][ticker] = ohlcv
        if not df.empty:
            result["dataframes"][ticker] = df
            anomalies = detect_anomalies(ticker, t_info.get("name", ticker), t_info["market"], df)
            result["anomalies"].extend(anomalies)

    elapsed = int((time.monotonic() - start) * 1000)
    log.info(
        "agent.complete",
        agent="data.market_data",
        fetched=len(result["ohlcv"]),
        anomalies=len(result["anomalies"]),
        duration_ms=elapsed,
    )
    return result
