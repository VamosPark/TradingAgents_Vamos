"""Typed DB repository.

All database access goes through this module — no raw SQL elsewhere.
SQLite with WAL mode (see connection.py).
"""

import json
import uuid
from datetime import datetime
from typing import Any

from ib_invest_agent.db.connection import get_connection
from ib_invest_agent.models.committee import CommitteeVerdict, CommitteeVote
from ib_invest_agent.models.portfolio import Holding, Portfolio, TradeRecord
from ib_invest_agent.utils.logger import get_logger

log = get_logger(__name__)


# ─────────────────────────────────────────────
# Users
# ─────────────────────────────────────────────

def ensure_user(user_id: str) -> None:
    """Create user row if it doesn't exist."""
    conn = get_connection()
    conn.execute(
        "INSERT OR IGNORE INTO users (user_id) VALUES (?)",
        (user_id,),
    )
    conn.commit()


# ─────────────────────────────────────────────
# Portfolio (read-only from analysis perspective)
# ─────────────────────────────────────────────

def get_portfolio(user_id: str) -> Portfolio | None:
    """Load current portfolio from DB. Returns None if user has no holdings."""
    conn = get_connection()
    rows = conn.execute(
        """
        SELECT ticker, name, market, sector, qty, avg_price, currency, acquired_date
        FROM user_portfolio
        WHERE user_id = ?
        ORDER BY market, ticker
        """,
        (user_id,),
    ).fetchall()

    cash_row = conn.execute(
        "SELECT krw_balance, usd_balance FROM user_cash WHERE user_id = ?",
        (user_id,),
    ).fetchone()

    holdings = [
        Holding(
            ticker=r["ticker"],
            name=r["name"],
            market=r["market"],
            sector=r["sector"] or "",
            qty=r["qty"],
            avg_price=r["avg_price"],
            currency=r["currency"],
            current_price=r["avg_price"],  # will be updated by market_data agent
        )
        for r in rows
    ]

    if not holdings and not cash_row:
        return None

    from ib_invest_agent.models.portfolio import CashBalance
    cash = CashBalance(
        krw=cash_row["krw_balance"] if cash_row else 0.0,
        usd=cash_row["usd_balance"] if cash_row else 0.0,
    )

    return Portfolio(
        user_id=user_id,
        snapshot_date=datetime.now().date(),
        holdings=holdings,
        cash=cash,
        total_value_krw=0.0,  # recalculated by state reader
    )


# ─────────────────────────────────────────────
# Portfolio updates (only on explicit user action)
# ─────────────────────────────────────────────

def apply_trade(trade: TradeRecord, portfolio_before: dict, portfolio_after: dict) -> None:
    """Write a trade and update user_portfolio + user_cash."""
    conn = get_connection()
    with conn:  # transaction
        # 1. Insert trade history
        conn.execute(
            """
            INSERT INTO trade_history
              (user_id, ticker, market, direction, qty, price, currency, fee, note,
               portfolio_before, portfolio_after)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                trade.user_id, trade.ticker, trade.market,
                trade.direction, trade.qty, trade.price, trade.currency,
                trade.fee, trade.note,
                json.dumps(portfolio_before), json.dumps(portfolio_after),
            ),
        )

        if trade.direction == "BUY":
            # Upsert holding
            existing = conn.execute(
                "SELECT qty, avg_price FROM user_portfolio WHERE user_id=? AND ticker=?",
                (trade.user_id, trade.ticker),
            ).fetchone()
            if existing:
                new_qty = existing["qty"] + trade.qty
                new_avg = (existing["qty"] * existing["avg_price"] + trade.qty * trade.price) / new_qty
                conn.execute(
                    "UPDATE user_portfolio SET qty=?, avg_price=?, updated_at=CURRENT_TIMESTAMP WHERE user_id=? AND ticker=?",
                    (new_qty, new_avg, trade.user_id, trade.ticker),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO user_portfolio (user_id, ticker, market, name, sector, qty, avg_price, currency)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (trade.user_id, trade.ticker, trade.market, trade.ticker, "", trade.qty, trade.price, trade.currency),
                )
            # Deduct cash
            if trade.currency == "KRW":
                conn.execute(
                    "UPDATE user_cash SET krw_balance = krw_balance - ?, updated_at=CURRENT_TIMESTAMP WHERE user_id=?",
                    (trade.qty * trade.price + trade.fee, trade.user_id),
                )
            else:
                conn.execute(
                    "UPDATE user_cash SET usd_balance = usd_balance - ?, updated_at=CURRENT_TIMESTAMP WHERE user_id=?",
                    (trade.qty * trade.price + trade.fee, trade.user_id),
                )

        elif trade.direction == "SELL":
            existing = conn.execute(
                "SELECT qty FROM user_portfolio WHERE user_id=? AND ticker=?",
                (trade.user_id, trade.ticker),
            ).fetchone()
            if existing:
                new_qty = existing["qty"] - trade.qty
                if new_qty <= 0:
                    conn.execute(
                        "DELETE FROM user_portfolio WHERE user_id=? AND ticker=?",
                        (trade.user_id, trade.ticker),
                    )
                else:
                    conn.execute(
                        "UPDATE user_portfolio SET qty=?, updated_at=CURRENT_TIMESTAMP WHERE user_id=? AND ticker=?",
                        (new_qty, trade.user_id, trade.ticker),
                    )
            # Add cash proceeds
            proceeds = trade.qty * trade.price - trade.fee
            if trade.currency == "KRW":
                conn.execute(
                    "UPDATE user_cash SET krw_balance = krw_balance + ?, updated_at=CURRENT_TIMESTAMP WHERE user_id=?",
                    (proceeds, trade.user_id),
                )
            else:
                conn.execute(
                    "UPDATE user_cash SET usd_balance = usd_balance + ?, updated_at=CURRENT_TIMESTAMP WHERE user_id=?",
                    (proceeds, trade.user_id),
                )


# ─────────────────────────────────────────────
# Analysis runs
# ─────────────────────────────────────────────

def create_run(user_id: str, scope: str, portfolio_snapshot: dict) -> str:
    """Start a new analysis run. Returns run_id."""
    run_id = str(uuid.uuid4())
    conn = get_connection()
    conn.execute(
        """
        INSERT INTO analysis_runs (run_id, user_id, analysis_scope, portfolio_snapshot)
        VALUES (?, ?, ?, ?)
        """,
        (run_id, user_id, scope, json.dumps(portfolio_snapshot)),
    )
    conn.commit()
    log.info("run.created", run_id=run_id, user_id=user_id, scope=scope)
    return run_id


def update_run(run_id: str, **fields: Any) -> None:
    """Update analysis_runs fields (status, market_environment, anomalies, etc.)."""
    conn = get_connection()
    set_clauses = []
    values = []
    for k, v in fields.items():
        set_clauses.append(f"{k} = ?")
        values.append(json.dumps(v) if isinstance(v, (dict, list)) else v)
    values.append(run_id)
    conn.execute(
        f"UPDATE analysis_runs SET {', '.join(set_clauses)} WHERE run_id = ?",  # noqa: S608
        values,
    )
    conn.commit()


def get_latest_run(user_id: str) -> dict | None:
    """Return the most recent completed run for a user."""
    conn = get_connection()
    row = conn.execute(
        """
        SELECT * FROM analysis_runs
        WHERE user_id = ? AND status = 'completed'
        ORDER BY run_date DESC LIMIT 1
        """,
        (user_id,),
    ).fetchone()
    return dict(row) if row else None


# ─────────────────────────────────────────────
# Analysis results (per ticker)
# ─────────────────────────────────────────────

def upsert_analysis_result(run_id: str, ticker: str, market: str, analysis_type: str, **fields: Any) -> None:
    """Insert or update a ticker's analysis result within a run."""
    conn = get_connection()
    # Build dynamic upsert
    all_fields = {"run_id": run_id, "ticker": ticker, "market": market, "analysis_type": analysis_type}
    for k, v in fields.items():
        all_fields[k] = json.dumps(v) if isinstance(v, (dict, list)) else v

    cols = ", ".join(all_fields.keys())
    placeholders = ", ".join(["?"] * len(all_fields))
    update_clause = ", ".join(f"{k}=excluded.{k}" for k in fields)

    conn.execute(
        f"INSERT INTO analysis_results ({cols}) VALUES ({placeholders}) "  # noqa: S608
        f"ON CONFLICT(run_id, ticker) DO UPDATE SET {update_clause}",
        list(all_fields.values()),
    )
    conn.commit()


# ─────────────────────────────────────────────
# Committee verdicts
# ─────────────────────────────────────────────

def save_committee_verdict(run_id: str, ticker: str, verdict: CommitteeVerdict, votes: list[CommitteeVote]) -> None:
    """Persist committee votes and final verdict."""
    vote_map = {v.member: v.model_dump() for v in votes}
    upsert_analysis_result(
        run_id=run_id,
        ticker=ticker,
        market=verdict.ticker.split(".")[-1] if "." in verdict.ticker else "US",
        analysis_type="portfolio",
        vote_bull=vote_map.get("bull"),
        vote_bear=vote_map.get("bear"),
        vote_neutral=vote_map.get("neutral"),
        final_verdict=verdict.final_verdict,
        vote_result=verdict.vote_result.model_dump(),
        vote_confidence=verdict.confidence,
        dissenting_opinion=verdict.dissenting_opinion,
    )


# ─────────────────────────────────────────────
# Reports
# ─────────────────────────────────────────────

def save_report(run_id: str, report_md: str, summary: str) -> None:
    conn = get_connection()
    conn.execute(
        """
        INSERT OR REPLACE INTO analysis_reports (run_id, report_md, report_summary)
        VALUES (?, ?, ?)
        """,
        (run_id, report_md, summary),
    )
    conn.commit()


def get_latest_report(user_id: str) -> dict | None:
    conn = get_connection()
    row = conn.execute(
        """
        SELECT r.report_md, r.report_summary, r.created_at, ar.run_id
        FROM analysis_reports r
        JOIN analysis_runs ar ON ar.run_id = r.run_id
        WHERE ar.user_id = ?
        ORDER BY r.created_at DESC LIMIT 1
        """,
        (user_id,),
    ).fetchone()
    return dict(row) if row else None


# ─────────────────────────────────────────────
# Data collection log
# ─────────────────────────────────────────────

def log_data_fetch(
    run_id: str,
    data_type: str,
    source: str,
    status: str,
    ticker: str | None = None,
    market: str | None = None,
    rows_fetched: int | None = None,
    latency_ms: int | None = None,
    error_msg: str | None = None,
) -> None:
    """Record a data fetch attempt in data_collection_log."""
    conn = get_connection()
    conn.execute(
        """
        INSERT INTO data_collection_log
          (run_id, ticker, market, data_type, source, status, rows_fetched, latency_ms, error_msg)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (run_id, ticker, market, data_type, source, status, rows_fetched, latency_ms, error_msg),
    )
    conn.commit()
