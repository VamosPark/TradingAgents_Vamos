-- IB Investment Agent — DB Schema
-- SQLite for MVP, PostgreSQL-ready (no SQLite-specific syntax)
-- Run: uv run python -m ib_invest_agent.db.migrate

-- ============================================================
-- CORE TABLES
-- ============================================================

CREATE TABLE IF NOT EXISTS users (
    user_id    TEXT PRIMARY KEY,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    settings   JSON DEFAULT '{}'  -- compliance limits, preferences
);

CREATE TABLE IF NOT EXISTS user_portfolio (
    user_id       TEXT NOT NULL,
    ticker        TEXT NOT NULL,
    market        TEXT NOT NULL CHECK (market IN ('KR', 'US')),
    name          TEXT NOT NULL,
    sector        TEXT,
    qty           INTEGER NOT NULL CHECK (qty > 0),
    avg_price     REAL NOT NULL CHECK (avg_price > 0),
    currency      TEXT NOT NULL CHECK (currency IN ('KRW', 'USD')),
    acquired_date DATE,
    updated_at    DATETIME DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id, ticker),
    FOREIGN KEY (user_id) REFERENCES users(user_id)
);

CREATE INDEX IF NOT EXISTS idx_portfolio_market ON user_portfolio(user_id, market);
CREATE INDEX IF NOT EXISTS idx_portfolio_sector ON user_portfolio(user_id, sector);

CREATE TABLE IF NOT EXISTS user_cash (
    user_id     TEXT PRIMARY KEY,
    krw_balance REAL NOT NULL DEFAULT 0 CHECK (krw_balance >= 0),
    usd_balance REAL NOT NULL DEFAULT 0 CHECK (usd_balance >= 0),
    updated_at  DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(user_id)
);

-- ============================================================
-- TRADE & AUDIT
-- ============================================================

CREATE TABLE IF NOT EXISTS trade_history (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id          TEXT NOT NULL,
    trade_date       DATETIME DEFAULT CURRENT_TIMESTAMP,
    ticker           TEXT NOT NULL,
    market           TEXT NOT NULL CHECK (market IN ('KR', 'US')),
    direction        TEXT NOT NULL CHECK (direction IN ('BUY', 'SELL', 'ADJUST')),
    qty              INTEGER NOT NULL CHECK (qty > 0),
    price            REAL NOT NULL CHECK (price > 0),
    currency         TEXT NOT NULL CHECK (currency IN ('KRW', 'USD')),
    fee              REAL DEFAULT 0 CHECK (fee >= 0),
    note             TEXT,               -- 유저 메모 (e.g., "주식분할 반영")
    portfolio_before JSON NOT NULL,      -- 변경 전 포트폴리오 스냅샷
    portfolio_after  JSON NOT NULL,      -- 변경 후 포트폴리오 스냅샷
    FOREIGN KEY (user_id) REFERENCES users(user_id)
);

CREATE INDEX IF NOT EXISTS idx_trade_user_date ON trade_history(user_id, trade_date DESC);
CREATE INDEX IF NOT EXISTS idx_trade_ticker    ON trade_history(ticker, trade_date DESC);

-- ============================================================
-- ANALYSIS RESULTS
-- ============================================================

-- 분석 실행 단위 (1 run = 1 full orchestration cycle)
CREATE TABLE IF NOT EXISTS analysis_runs (
    run_id              TEXT PRIMARY KEY,  -- UUID4
    user_id             TEXT NOT NULL,
    run_date            DATETIME DEFAULT CURRENT_TIMESTAMP,
    analysis_scope      TEXT NOT NULL CHECK (analysis_scope IN ('full', 'quick')),
    market_environment  JSON,              -- light scan 결과 전체 (MarketEnvironment)
    anomalies           JSON,              -- 감지된 이상 신호 종목 목록
    portfolio_snapshot  JSON NOT NULL,     -- 분석 시점 포트폴리오 스냅샷
    status              TEXT DEFAULT 'running' CHECK (status IN ('running', 'completed', 'failed')),
    duration_ms         INTEGER,
    error_log           TEXT,
    llm_model           TEXT DEFAULT 'gemma-4',
    total_tokens        INTEGER DEFAULT 0,
    FOREIGN KEY (user_id) REFERENCES users(user_id)
);

CREATE INDEX IF NOT EXISTS idx_runs_user_date ON analysis_runs(user_id, run_date DESC);

-- 종목별 분석 결과 (run 내 개별 종목)
CREATE TABLE IF NOT EXISTS analysis_results (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id             TEXT NOT NULL,
    ticker             TEXT NOT NULL,
    market             TEXT NOT NULL CHECK (market IN ('KR', 'US')),
    analysis_type      TEXT NOT NULL CHECK (analysis_type IN ('portfolio', 'anomaly')),

    -- Tier 2: Analyst scores (-1.0 to +1.0)
    quant_score        REAL,
    qual_score         REAL,
    technical_score    REAL,
    sector_score       REAL,
    sentiment_score    REAL,

    -- Tier 3: Synthesis
    composite_score    JSON,              -- full CompositeScore breakdown
    fair_value         REAL,              -- currency matches ticker market
    target_price_bull  REAL,
    target_price_base  REAL,
    target_price_bear  REAL,

    -- Tier 4: Committee votes
    vote_bull          JSON,              -- {verdict, confidence, reasoning, key_arguments}
    vote_bear          JSON,
    vote_neutral       JSON,
    final_verdict      TEXT CHECK (final_verdict IN ('STRONG_BUY','BUY','HOLD','SELL','STRONG_SELL','ADD','TRIM')),
    vote_result        JSON,              -- {buy: 2, hold: 0, sell: 1}
    vote_confidence    TEXT CHECK (vote_confidence IN ('HIGH', 'MEDIUM', 'LOW')),
    dissenting_opinion TEXT,

    -- Tier 5: Risk & Compliance
    risk_metrics       JSON,              -- {var_1d, var_5d, max_drawdown, stress_results}
    compliance_pass    BOOLEAN,
    compliance_notes   TEXT,

    -- Final action
    recommended_action TEXT CHECK (recommended_action IN ('BUY','SELL','HOLD','ADD','TRIM')),
    recommended_weight REAL,             -- target portfolio weight (0.0 to 1.0)
    action_reasoning   TEXT,

    FOREIGN KEY (run_id) REFERENCES analysis_runs(run_id)
);

CREATE INDEX IF NOT EXISTS idx_results_run        ON analysis_results(run_id);
CREATE INDEX IF NOT EXISTS idx_results_ticker     ON analysis_results(ticker, run_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_results_run_ticker ON analysis_results(run_id, ticker);

-- 생성된 리포트
CREATE TABLE IF NOT EXISTS analysis_reports (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id         TEXT NOT NULL UNIQUE,
    report_md      TEXT NOT NULL,        -- full Markdown report
    report_summary TEXT,                 -- 1-paragraph executive summary
    created_at     DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (run_id) REFERENCES analysis_runs(run_id)
);

-- ============================================================
-- MARKET DATA CACHE (reduces API calls for repeated runs)
-- ============================================================

CREATE TABLE IF NOT EXISTS market_data_cache (
    ticker     TEXT NOT NULL,
    market     TEXT NOT NULL CHECK (market IN ('KR', 'US')),
    data_date  DATE NOT NULL,
    data_type  TEXT NOT NULL CHECK (data_type IN ('ohlcv', 'fundamental', 'macro', 'sentiment')),
    data       JSON NOT NULL,
    fetched_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    source     TEXT,                     -- 'pykrx', 'yfinance', 'dart', 'fred', etc.
    PRIMARY KEY (ticker, data_date, data_type)
);

CREATE INDEX IF NOT EXISTS idx_cache_date ON market_data_cache(data_date DESC);

-- ============================================================
-- DATA COLLECTION LOG (tracks every fetch per run)
-- ============================================================

-- 데이터 수집 이력: 어떤 run에서 어떤 소스로 무엇을 가져왔는지
CREATE TABLE IF NOT EXISTS data_collection_log (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id       TEXT NOT NULL,
    ticker       TEXT,                              -- NULL for market-level data (macro, indexes)
    market       TEXT CHECK (market IN ('KR', 'US')),
    data_type    TEXT NOT NULL CHECK (data_type IN ('ohlcv', 'fundamental', 'macro', 'sentiment', 'news', 'index')),
    source       TEXT NOT NULL,                    -- 'pykrx', 'yfinance', 'dart', 'fred', 'bok', 'newsapi', etc.
    status       TEXT NOT NULL CHECK (status IN ('ok', 'fallback', 'failed', 'cached')),
    rows_fetched INTEGER,                          -- number of rows / records fetched
    latency_ms   INTEGER,
    fetched_at   DATETIME DEFAULT CURRENT_TIMESTAMP,
    error_msg    TEXT,
    FOREIGN KEY (run_id) REFERENCES analysis_runs(run_id)
);

CREATE INDEX IF NOT EXISTS idx_dclog_run    ON data_collection_log(run_id);
CREATE INDEX IF NOT EXISTS idx_dclog_ticker ON data_collection_log(ticker, fetched_at DESC);
CREATE INDEX IF NOT EXISTS idx_dclog_status ON data_collection_log(status, fetched_at DESC);
