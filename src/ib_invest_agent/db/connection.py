"""SQLite connection manager. PostgreSQL-ready via env var."""

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from ib_invest_agent.utils.logger import get_logger

log = get_logger(__name__)

_DB_PATH = Path(os.getenv("DB_PATH", "ib_invest.db"))


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(str(_DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


@contextmanager
def transaction():
    """Context manager for a DB transaction. Commits on exit, rolls back on error."""
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
