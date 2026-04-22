"""DB migration runner.

Usage:
    uv run python -m ib_invest_agent.db.migrate
    uv run python -m ib_invest_agent.db.migrate --seed
"""

import argparse
from pathlib import Path

from ib_invest_agent.db.connection import get_connection
from ib_invest_agent.utils.logger import get_logger

log = get_logger(__name__)

SCHEMA_PATH = Path(__file__).parent.parent.parent.parent / "db" / "schema.sql"
SEEDS_PATH = Path(__file__).parent.parent.parent.parent / "db" / "seeds"


def run_schema() -> None:
    sql = SCHEMA_PATH.read_text()
    conn = get_connection()
    conn.executescript(sql)
    conn.commit()
    conn.close()
    log.info("db.migrate", status="schema applied", path=str(SCHEMA_PATH))


def run_seeds() -> None:
    for seed_file in sorted(SEEDS_PATH.glob("*.sql")):
        sql = seed_file.read_text()
        conn = get_connection()
        conn.executescript(sql)
        conn.commit()
        conn.close()
        log.info("db.seed", file=seed_file.name, status="applied")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", action="store_true", help="Also insert seed data")
    args = parser.parse_args()

    run_schema()
    if args.seed:
        run_seeds()
