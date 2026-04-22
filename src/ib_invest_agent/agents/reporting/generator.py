"""Tier 7 — Report Generator.

Compiles all analysis results into a structured Markdown report.
Saves to reports/ directory and to the analysis_reports DB table.
"""

import time
from datetime import datetime
from pathlib import Path

from ib_invest_agent.db import repository as repo
from ib_invest_agent.models.committee import CommitteeVerdict
from ib_invest_agent.models.market import MarketEnvironment
from ib_invest_agent.models.portfolio import Portfolio
from ib_invest_agent.utils.logger import get_logger

log = get_logger(__name__)

REPORTS_DIR = Path(__file__).parents[5] / "reports"


async def run(
    run_id: str,
    user_id: str,
    scope: str,
    portfolio: Portfolio | None,
    market_env: MarketEnvironment | None,
    verdicts: dict[str, CommitteeVerdict],  # ticker → verdict
    run_duration_ms: int = 0,
) -> str:
    """Generate and persist the full Markdown analysis report.

    Returns the report Markdown string.
    """
    start = time.monotonic()
    log.info("agent.start", agent="reporting.generator", run_id=run_id, tickers=len(verdicts))

    report_md = _build_report(run_id, scope, portfolio, market_env, verdicts, run_duration_ms)
    summary = _extract_summary(verdicts)

    # Save to DB
    repo.save_report(run_id, report_md, summary)

    # Save to reports/ directory
    REPORTS_DIR.mkdir(exist_ok=True)
    date_str = datetime.now().strftime("%Y-%m-%d")
    fname = REPORTS_DIR / f"{date_str}_{scope}_analysis.md"
    fname.write_text(report_md, encoding="utf-8")

    elapsed = int((time.monotonic() - start) * 1000)
    log.info(
        "agent.complete",
        agent="reporting.generator",
        run_id=run_id,
        report_path=str(fname),
        duration_ms=elapsed,
    )
    log.info("report.generated", run_id=run_id, sections=7, tickers_analyzed=len(verdicts))
    return report_md


# ─────────────────────────────────────────────
# Report builder
# ─────────────────────────────────────────────

def _build_report(
    run_id: str,
    scope: str,
    portfolio: Portfolio | None,
    market_env: MarketEnvironment | None,
    verdicts: dict[str, CommitteeVerdict],
    run_duration_ms: int,
) -> str:
    now = datetime.now().strftime("%Y-%m-%d %H:%M KST")
    lines: list[str] = []

    # Header
    lines += [
        f"# IB Investment Agent — Analysis Report",
        f"",
        f"**Date**: {now}  ",
        f"**Scope**: `{scope}`  ",
        f"**Run ID**: `{run_id}`  ",
        f"**Analysis duration**: {run_duration_ms / 1000:.1f}s",
        f"",
    ]

    # Executive Summary
    lines += ["## Executive Summary", ""]
    if verdicts:
        buy_list = [t for t, v in verdicts.items() if v.final_verdict in ("BUY", "STRONG_BUY")]
        sell_list = [t for t, v in verdicts.items() if v.final_verdict in ("SELL", "STRONG_SELL")]
        hold_list = [t for t, v in verdicts.items() if v.final_verdict == "HOLD"]
        lines.append(f"Analyzed **{len(verdicts)}** ticker(s). "
                     f"BUY: **{len(buy_list)}**, HOLD: **{len(hold_list)}**, SELL: **{len(sell_list)}**.")
        if buy_list:
            lines.append(f"Recommended buys: {', '.join(f'`{t}`' for t in buy_list)}")
        if sell_list:
            lines.append(f"Recommended sells: {', '.join(f'`{t}`' for t in sell_list)}")
    lines.append("")

    # Market Overview
    if market_env:
        lines += ["## Market Overview", ""]
        lines.append(f"**Scan date**: {market_env.scan_date}")
        lines.append("")
        lines.append("| Market | Close | Change% |")
        lines.append("|--------|-------|---------|")
        for mid, idx in market_env.markets.items():
            sign = "+" if idx.change_pct >= 0 else ""
            lines.append(f"| {mid} | {idx.close:,.0f} | {sign}{idx.change_pct:.2f}% |")
        lines.append("")

        macro = market_env.macro_snapshot
        lines.append("**Macro indicators**")
        if macro.kr_rate:
            lines.append(f"- KR 기준금리: {macro.kr_rate}%")
        if macro.us_rate:
            lines.append(f"- US Fed Rate: {macro.us_rate}%")
        if macro.usd_krw:
            lines.append(f"- USD/KRW: {macro.usd_krw:,.0f}")
        lines.append("")

        if market_env.anomalies:
            lines += ["### Anomalies Detected", ""]
            for a in market_env.anomalies:
                lines.append(f"- **{a.ticker}** ({a.market}): `{a.signal}` — {a.detail}")
            lines.append("")

    # Portfolio Snapshot
    if portfolio and portfolio.holdings:
        lines += ["## Portfolio Snapshot", ""]
        lines.append(f"**Total value**: ₩{portfolio.total_value_krw:,.0f}")
        lines.append("")
        lines.append("| Ticker | Name | Qty | Avg Price | PnL% | Weight |")
        lines.append("|--------|------|-----|-----------|------|--------|")
        for h in portfolio.holdings:
            pnl = f"{h.pnl_pct:+.2f}%" if h.pnl_pct is not None else "—"
            w = f"{h.weight * 100:.1f}%" if h.weight is not None else "—"
            lines.append(f"| {h.ticker} | {h.name} | {h.qty:,} | {h.avg_price:,.0f} | {pnl} | {w} |")
        lines.append("")

    # Committee Verdicts
    lines += ["## Investment Committee Verdicts", ""]
    for ticker, v in verdicts.items():
        verdict_icon = {"STRONG_BUY": "🟢🟢", "BUY": "🟢", "HOLD": "🟡", "SELL": "🔴", "STRONG_SELL": "🔴🔴"}.get(v.final_verdict, "⚪")
        lines.append(f"### {ticker} — {verdict_icon} {v.final_verdict} ({v.confidence})")
        lines.append("")
        vr = v.vote_result
        lines.append(f"**Votes**: BUY {vr.buy} / HOLD {vr.hold} / SELL {vr.sell}")
        if v.consensus_target_price:
            lines.append(f"**Consensus target**: {v.consensus_target_price:,.2f}")
        lines.append("")
        lines.append(f"**Majority reasoning**: {v.majority_reasoning}")
        if v.dissenting_opinion:
            d = v.dissenting_opinion
            lines.append(f"**Dissent** ({d.get('member', '?')}): {d.get('argument', '')}")
        if v.needs_more_analysis:
            lines.append("")
            lines.append("> ⚠️ Split vote — additional analysis recommended.")
        lines.append("")

    # Footer
    lines += [
        "---",
        "",
        "*This report is generated by IB Investment Agent for analysis purposes only.*  ",
        "*Not financial advice. No direct trading execution performed.*",
    ]

    return "\n".join(lines)


def _extract_summary(verdicts: dict[str, CommitteeVerdict]) -> str:
    if not verdicts:
        return "No tickers analyzed."
    buy = [t for t, v in verdicts.items() if v.final_verdict in ("BUY", "STRONG_BUY")]
    sell = [t for t, v in verdicts.items() if v.final_verdict in ("SELL", "STRONG_SELL")]
    return (
        f"Analyzed {len(verdicts)} ticker(s). "
        f"BUY recommendations: {', '.join(buy) or 'none'}. "
        f"SELL recommendations: {', '.join(sell) or 'none'}."
    )
