"""Shared pytest fixtures."""

import json
from pathlib import Path

import pytest

FIXTURES_DIR = Path(__file__).parent / "fixtures"


@pytest.fixture
def sample_portfolio():
    return {
        "user_id": "user_dev",
        "snapshot_date": "2026-04-07",
        "holdings": [
            {
                "ticker": "005930.KS", "name": "삼성전자", "market": "KR",
                "sector": "IT/반도체", "qty": 100, "avg_price": 72000,
                "current_price": 68500, "pnl_pct": -4.86,
                "weight": 0.35, "currency": "KRW",
            },
            {
                "ticker": "AAPL", "name": "Apple", "market": "US",
                "sector": "Technology", "qty": 10, "avg_price": 175.0,
                "current_price": 189.0, "pnl_pct": 8.0,
                "weight": 0.20, "currency": "USD",
            },
        ],
        "cash": {"krw": 7500000, "usd": 2000},
        "total_value_krw": 50000000,
    }


@pytest.fixture
def sample_market_environment():
    return {
        "scan_date": "2026-04-07",
        "markets": {
            "KOSPI":  {"close": 2650, "change_pct": -0.8, "volume_vs_avg": 1.2, "vix_or_vkospi": 18.5},
            "KOSDAQ": {"close": 870, "change_pct": -1.2, "volume_vs_avg": 0.9},
            "S&P500": {"close": 5820, "change_pct": 0.3, "vix_or_vkospi": 15.2},
            "NASDAQ": {"close": 18900, "change_pct": 0.5, "volume_vs_avg": 1.1},
        },
        "macro_snapshot": {
            "kr_rate": 3.25, "us_rate": 4.50, "usd_krw": 1380,
        },
        "sector_heatmap": {"KR": {}, "US": {}},
        "anomalies": [],
    }
