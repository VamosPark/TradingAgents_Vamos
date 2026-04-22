"""Tier 0 — Orchestrator (CIO / Portfolio Manager).

Drives the full 7-tier analysis pipeline using LangGraph StateGraph.

Pipeline flow:
  load_portfolio → fetch_market_data → fetch_macro
       → [if deep scope] synthesize_tickers → run_committee → generate_report
       → [always] generate_report (light scan summary for quick scope)
"""

import asyncio
import time
from typing import TypedDict

from langgraph.graph import END, StateGraph

from ib_invest_agent.agents import reporting
from ib_invest_agent.agents.committee import verdict as committee_verdict
from ib_invest_agent.agents.data import macro as macro_agent
from ib_invest_agent.agents.data import market_data as md_agent
from ib_invest_agent.agents.reporting import generator as report_gen
from ib_invest_agent.agents.state import reader as portfolio_reader
from ib_invest_agent.agents.synthesis import synthesizer
from ib_invest_agent.db import repository as repo
from ib_invest_agent.models.market import MarketEnvironment, MacroSnapshot
from ib_invest_agent.utils.logger import get_logger

log = get_logger(__name__)


# ─────────────────────────────────────────────
# LangGraph State
# ─────────────────────────────────────────────

class PipelineState(TypedDict, total=False):
    run_id: str
    user_id: str
    scope: str                           # 'full' | 'quick'
    portfolio: dict | None               # serialized Portfolio
    tickers: list[dict]                  # [{"ticker":..., "name":..., "market":...}]
    market_data: dict                    # output from market_data agent
    macro: dict | None                   # serialized MacroSnapshot
    market_env: dict | None              # serialized MarketEnvironment
    analysis_results: dict               # ticker → serialized AnalysisResult
    verdicts: dict                       # ticker → serialized CommitteeVerdict
    report_md: str
    error: str | None


# ─────────────────────────────────────────────
# Node implementations
# ─────────────────────────────────────────────

async def node_load_portfolio(state: PipelineState) -> PipelineState:
    portfolio = await portfolio_reader.run(state["user_id"])
    tickers: list[dict] = []
    if portfolio:
        tickers = [
            {"ticker": h.ticker, "name": h.name, "market": h.market}
            for h in portfolio.holdings
        ]
    return {**state, "portfolio": portfolio.model_dump() if portfolio else None, "tickers": tickers}


async def node_fetch_market_data(state: PipelineState) -> PipelineState:
    result = await md_agent.run(
        run_id=state["run_id"],
        tickers=state.get("tickers", []),
        fetch_indexes=True,
    )
    # Serialize for state (pandas DataFrames can't go in TypedDict → store ticker list only)
    md_serializable = {
        "indexes": {k: v.model_dump() for k, v in result["indexes"].items()},
        "ohlcv": {k: v.model_dump() for k, v in result["ohlcv"].items()},
        "anomalies": [a.model_dump() for a in result["anomalies"]],
        "_dataframes_ref": result["dataframes"],  # kept in memory, not serialized
    }

    # Merge anomaly tickers into analysis list
    tickers = list(state.get("tickers", []))
    existing = {t["ticker"] for t in tickers}
    for a in result["anomalies"]:
        if a.ticker not in existing:
            tickers.append({"ticker": a.ticker, "name": a.ticker, "market": a.market})
            existing.add(a.ticker)

    repo.update_run(state["run_id"], anomalies=[a.model_dump() for a in result["anomalies"]])
    return {**state, "market_data": md_serializable, "tickers": tickers}


async def node_fetch_macro(state: PipelineState) -> PipelineState:
    macro = await macro_agent.run(state["run_id"])

    # Build MarketEnvironment from collected data
    from ib_invest_agent.models.market import Anomaly, MarketIndex, MarketEnvironment
    from datetime import date
    md = state.get("market_data", {})

    indexes = {k: MarketIndex(**v) for k, v in md.get("indexes", {}).items()}
    anomalies = [Anomaly(**a) for a in md.get("anomalies", [])]

    market_env = MarketEnvironment(
        scan_date=date.today(),
        markets=indexes,
        macro_snapshot=macro,
        sector_heatmap={"KR": {}, "US": {}},
        anomalies=anomalies,
    )
    repo.update_run(state["run_id"], market_environment=market_env.model_dump(mode="json"))

    return {**state, "macro": macro.model_dump(), "market_env": market_env.model_dump(mode="json")}


async def node_synthesize(state: PipelineState) -> PipelineState:
    """Run synthesizer for each ticker (can run in parallel)."""
    tickers = state.get("tickers", [])
    if not tickers:
        return {**state, "analysis_results": {}}

    md = state.get("market_data", {})
    ohlcv_map = md.get("ohlcv", {})
    df_map = md.get("_dataframes_ref", {})
    macro_dict = state.get("macro")

    from ib_invest_agent.models.market import MacroSnapshot, StandardOHLCV
    macro = MacroSnapshot(**macro_dict) if macro_dict else None

    async def _synth_one(t_info: dict):
        ticker = t_info["ticker"]
        ohlcv_data = ohlcv_map.get(ticker)
        ohlcv = StandardOHLCV(**ohlcv_data) if ohlcv_data else None
        result = await synthesizer.run(
            ticker=ticker,
            market=t_info["market"],
            analysis_type="anomaly" if ticker not in {h["ticker"] for h in state.get("tickers", [])[:len(state.get("portfolio", {}).get("holdings", []))]} else "portfolio",
            ohlcv=ohlcv,
            ohlcv_df=df_map.get(ticker),
            macro=macro,
        )
        repo.upsert_analysis_result(
            run_id=state["run_id"],
            ticker=ticker,
            market=t_info["market"],
            analysis_type=result.analysis_type,
            composite_score=result.composite_score.model_dump() if result.composite_score else None,
            fair_value=result.fair_value,
            target_price_bull=result.target_price_bull,
            target_price_base=result.target_price_base,
            target_price_bear=result.target_price_bear,
        )
        return ticker, result

    results = await asyncio.gather(*[_synth_one(t) for t in tickers], return_exceptions=True)
    analysis_results = {}
    for r in results:
        if isinstance(r, Exception):
            log.warning("orchestrator.synth_error", error=str(r))
        else:
            ticker, ar = r
            analysis_results[ticker] = ar.model_dump()

    return {**state, "analysis_results": analysis_results}


async def node_committee(state: PipelineState) -> PipelineState:
    """Run 3-agent committee vote for each ticker in parallel."""
    analysis_results = state.get("analysis_results", {})
    if not analysis_results:
        return {**state, "verdicts": {}}

    from ib_invest_agent.models.analysis import AnalysisResult, CompositeScore
    macro_context = state.get("macro")

    async def _vote_one(ticker: str, ar_dict: dict):
        # Reconstruct AnalysisResult from dict
        cs = ar_dict.get("composite_score")
        ar = AnalysisResult(
            ticker=ticker,
            market=ar_dict["market"],
            analysis_type=ar_dict["analysis_type"],
            composite_score=CompositeScore(**cs) if cs else None,
            preliminary_verdict=ar_dict.get("preliminary_verdict"),
            fair_value=ar_dict.get("fair_value"),
            target_price_bull=ar_dict.get("target_price_bull"),
            target_price_base=ar_dict.get("target_price_base"),
            target_price_bear=ar_dict.get("target_price_bear"),
        )
        verdict = await committee_verdict.run(ar, macro_context)
        repo.save_committee_verdict(state["run_id"], ticker, verdict, [])
        return ticker, verdict

    results = await asyncio.gather(
        *[_vote_one(t, ar) for t, ar in analysis_results.items()],
        return_exceptions=True,
    )
    verdicts = {}
    for r in results:
        if isinstance(r, Exception):
            log.warning("orchestrator.committee_error", error=str(r))
        else:
            ticker, v = r
            verdicts[ticker] = v

    return {**state, "verdicts": verdicts}


async def node_report(state: PipelineState) -> PipelineState:
    """Generate the final Markdown report."""
    from ib_invest_agent.models.market import MarketEnvironment
    from ib_invest_agent.models.portfolio import Portfolio

    portfolio = Portfolio(**state["portfolio"]) if state.get("portfolio") else None
    me_dict = state.get("market_env")
    market_env = MarketEnvironment(**me_dict) if me_dict else None

    verdicts = state.get("verdicts", {})

    t0 = time.monotonic()
    report_md = await report_gen.run(
        run_id=state["run_id"],
        user_id=state["user_id"],
        scope=state["scope"],
        portfolio=portfolio,
        market_env=market_env,
        verdicts=verdicts,
        run_duration_ms=int((time.monotonic() - t0) * 1000),
    )
    repo.update_run(state["run_id"], status="completed")
    return {**state, "report_md": report_md}


# ─────────────────────────────────────────────
# Routing
# ─────────────────────────────────────────────

def route_after_macro(state: PipelineState) -> str:
    """Skip deep analysis for quick scope."""
    if state.get("scope") == "quick":
        return "report"
    if not state.get("tickers"):
        return "report"
    return "synthesize"


# ─────────────────────────────────────────────
# Graph assembly
# ─────────────────────────────────────────────

def build_graph() -> StateGraph:
    g = StateGraph(PipelineState)

    g.add_node("load_portfolio",    node_load_portfolio)
    g.add_node("fetch_market_data", node_fetch_market_data)
    g.add_node("fetch_macro",       node_fetch_macro)
    g.add_node("synthesize",        node_synthesize)
    g.add_node("committee",         node_committee)
    g.add_node("report",            node_report)

    g.set_entry_point("load_portfolio")
    g.add_edge("load_portfolio",    "fetch_market_data")
    g.add_edge("fetch_market_data", "fetch_macro")
    g.add_conditional_edges("fetch_macro", route_after_macro, {"synthesize": "synthesize", "report": "report"})
    g.add_edge("synthesize",        "committee")
    g.add_edge("committee",         "report")
    g.add_edge("report",            END)

    return g.compile()


# ─────────────────────────────────────────────
# Public entrypoint
# ─────────────────────────────────────────────

async def run(user_id: str, scope: str = "full") -> dict:
    """Run the full analysis pipeline.

    Args:
        user_id: User whose portfolio to analyze.
        scope: 'full' (deep analysis + committee) or 'quick' (light scan only).

    Returns:
        Final PipelineState dict with report_md and verdicts.
    """
    start = time.monotonic()
    repo.ensure_user(user_id)
    run_id = repo.create_run(user_id, scope, {})

    log.info("orchestrator.start", run_id=run_id, user_id=user_id, scope=scope)

    graph = build_graph()
    initial_state: PipelineState = {
        "run_id": run_id,
        "user_id": user_id,
        "scope": scope,
    }

    try:
        final_state = await graph.ainvoke(initial_state)
    except Exception as e:
        repo.update_run(run_id, status="failed", error_log=str(e))
        log.error("orchestrator.failed", run_id=run_id, error=str(e))
        raise

    elapsed = int((time.monotonic() - start) * 1000)
    log.info("orchestrator.complete", run_id=run_id, duration_ms=elapsed)
    return final_state
