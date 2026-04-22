"""CLI entrypoint for IB Investment Agent.

Usage:
    uv run python -m ib_invest_agent.main --scope full
    uv run python -m ib_invest_agent.main --scope quick
    uv run python -m ib_invest_agent.main update-portfolio \\
        --ticker 005930.KS --direction BUY --qty 50 --price 72000 --currency KRW
"""

import argparse
import asyncio
import sys

from ib_invest_agent.agents import orchestrator
from ib_invest_agent.agents.state import updater as portfolio_updater
from ib_invest_agent.db.migrate import run_migrations
from ib_invest_agent.utils.logger import configure_logging, get_logger

log = get_logger(__name__)

DEFAULT_USER = "user_dev"


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ib-invest-agent",
        description="IB Investment Agent — multi-agent portfolio analysis",
    )
    sub = parser.add_subparsers(dest="command")

    # run-analysis (default)
    run_p = sub.add_parser("run", help="Run analysis pipeline (default command)")
    run_p.add_argument("--scope", choices=["full", "quick"], default="full")
    run_p.add_argument("--user", default=DEFAULT_USER)

    # update-portfolio
    up_p = sub.add_parser("update-portfolio", help="Record a trade and update portfolio")
    up_p.add_argument("--ticker", required=True)
    up_p.add_argument("--direction", choices=["BUY", "SELL", "ADJUST"], required=True)
    up_p.add_argument("--qty", type=int, required=True)
    up_p.add_argument("--price", type=float, required=True)
    up_p.add_argument("--currency", choices=["KRW", "USD"], required=True)
    up_p.add_argument("--market", choices=["KR", "US"], default=None)
    up_p.add_argument("--fee", type=float, default=0.0)
    up_p.add_argument("--note", default=None)
    up_p.add_argument("--user", default=DEFAULT_USER)

    # migrate
    sub.add_parser("migrate", help="Initialize or migrate DB schema")

    # data-check
    dc_p = sub.add_parser("data-check", help="Check API data source health")
    dc_p.add_argument("--user", default=DEFAULT_USER)

    return parser


async def _run_analysis(args) -> None:
    state = await orchestrator.run(user_id=args.user, scope=args.scope)
    report = state.get("report_md", "")
    if report:
        print("\n" + "=" * 60)
        print(report[:3000])  # print first 3000 chars; full report is in reports/
        print("=" * 60)
        print(f"\nFull report saved to reports/ and DB (run_id: {state.get('run_id')})")
    else:
        print("No report generated.")


async def _update_portfolio(args) -> None:
    # Infer market from ticker if not specified
    market = args.market
    if market is None:
        market = "KR" if (args.ticker.endswith(".KS") or args.ticker.endswith(".KQ")) else "US"

    result = await portfolio_updater.run(
        user_id=args.user,
        ticker=args.ticker,
        market=market,
        direction=args.direction,
        qty=args.qty,
        price=args.price,
        currency=args.currency,
        fee=args.fee,
        note=args.note,
    )
    trade = result["trade"]
    print(f"Trade recorded: {trade['direction']} {trade['qty']} x {trade['ticker']} @ {trade['price']:,.0f} {trade['currency']}")


async def _data_check(args) -> None:
    """Quick API health check — prints status of each data source."""
    import httpx
    sources = {
        "Ollama": "http://localhost:11434/api/tags",
        "pykrx": None,   # library-based, no HTTP check
        "yfinance": None,
    }
    print(f"{'Source':<20} {'Status':<10} {'Note'}")
    print("-" * 50)
    for src, url in sources.items():
        if url:
            try:
                async with httpx.AsyncClient(timeout=5.0) as client:
                    r = await client.get(url)
                status = "OK" if r.status_code == 200 else f"HTTP {r.status_code}"
            except Exception as e:
                status = f"FAIL ({e.__class__.__name__})"
            print(f"{src:<20} {status:<10}")
        else:
            print(f"{src:<20} {'N/A':<10} library-based")


def main() -> None:
    configure_logging()
    parser = _build_parser()
    args = parser.parse_args()

    if args.command == "migrate" or args.command is None and "--migrate" in sys.argv:
        run_migrations()
        print("DB migration complete.")
        return

    if args.command == "update-portfolio":
        asyncio.run(_update_portfolio(args))
    elif args.command == "data-check":
        asyncio.run(_data_check(args))
    elif args.command == "run" or args.command is None:
        # Default: run analysis
        if args.command is None:
            # Re-parse with default scope
            args = argparse.Namespace(command="run", scope="full", user=DEFAULT_USER)
        asyncio.run(_run_analysis(args))
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
