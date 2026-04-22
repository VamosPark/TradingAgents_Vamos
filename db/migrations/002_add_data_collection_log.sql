-- Migration 002: Add data_collection_log table
-- Tracks every API fetch per analysis run for audit and /data-check skill.

CREATE TABLE IF NOT EXISTS data_collection_log (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id       TEXT NOT NULL,
    ticker       TEXT,
    market       TEXT CHECK (market IN ('KR', 'US')),
    data_type    TEXT NOT NULL CHECK (data_type IN ('ohlcv', 'fundamental', 'macro', 'sentiment', 'news', 'index')),
    source       TEXT NOT NULL,
    status       TEXT NOT NULL CHECK (status IN ('ok', 'fallback', 'failed', 'cached')),
    rows_fetched INTEGER,
    latency_ms   INTEGER,
    fetched_at   DATETIME DEFAULT CURRENT_TIMESTAMP,
    error_msg    TEXT,
    FOREIGN KEY (run_id) REFERENCES analysis_runs(run_id)
);

CREATE INDEX IF NOT EXISTS idx_dclog_run    ON data_collection_log(run_id);
CREATE INDEX IF NOT EXISTS idx_dclog_ticker ON data_collection_log(ticker, fetched_at DESC);
CREATE INDEX IF NOT EXISTS idx_dclog_status ON data_collection_log(status, fetched_at DESC);
