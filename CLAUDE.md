# IB Investment Agent

IB(투자은행) 리서치-투자 의사결정 프로세스를 multi-agent 아키텍처로 구현.
각 에이전트는 IB 조직의 실제 역할(CIO, Analyst, Risk Manager 등)에 1:1 매핑된다.

**분석만 수행 — 직접 매매 없음.** DB에서 포트폴리오를 읽고, Buy/Sell/Hold 판정을 리포트로 제공.

## What this project does

1. 4개 시장(KOSPI, KOSDAQ, S&P500, NASDAQ) 상시 모니터링 (light scan)
2. 포트폴리오 보유 종목 + 이상 신호 종목 심층 분석 (deep analysis)
3. 3인 Investment Committee 독립 투표 (Bull / Bear / Neutral)
4. 리스크 검증 후 분석 결과 리포트 생성

## Architecture (7 Tiers)

```
Orchestrator (T0) → Data Collection (T1) → Analysis (T2) → Synthesis (T3)
→ Committee 3-agent voting (T4) → Risk & Compliance (T5)
→ Portfolio State read-only (T6) → Report (T7)
```

Full architecture reference: `ib-invest-agent.plan.md`

## Tech Stack

- **Python 3.12+**, `uv` for package management
- **LLM**: Gemma 4 via `google-genai` SDK (primary), Claude API (fallback)
- **Agent framework**: LangGraph
- **DB**: SQLite (MVP) → PostgreSQL
- **Data**: pykrx, yfinance, DART API, FRED API, BOK API
- **Analysis**: pandas, numpy, pandas-ta
- **Config**: pydantic-settings + YAML
- **Logging**: structlog (JSON format)
- **Testing**: pytest

## Coding Conventions

### General

- Python 3.12+ features OK (`match/case`, type union `X | Y`)
- Type hints on all public functions. Use Pydantic models for data transfer between agents
- Korean comments OK for domain-specific logic. Docstrings in English
- `uv run` to execute, `uv add` to add dependencies

### Agent Pattern

Every agent follows this structure:

```python
# src/ib_invest_agent/agents/{tier}/{agent_name}.py
from ib_invest_agent.models import SomeInput, SomeOutput
from ib_invest_agent.utils.logger import get_logger

log = get_logger(__name__)

async def run(input: SomeInput, context: RunContext) -> SomeOutput:
    """Single entry point. Pure function: input → output."""
    log.info("agent.start", agent=__name__, ticker=input.ticker)
    # ... implementation ...
    log.info("agent.complete", agent=__name__, duration_ms=elapsed)
    return result
```

- Each agent has ONE `async def run()` entry point
- Agents are stateless — all state flows through input/output
- Use `RunContext` for shared config (run_id, user_id, db connection, llm client)
- Never import one agent from another. Orchestrator handles all wiring

### LLM (Gemma 4)

- All LLM calls go through `src/ib_invest_agent/llm/client.py`
- Use structured output (JSON mode) for committee votes and scores
- Prompts loaded from `config/committee_prompts.yaml` — not hardcoded
- Always log token usage: `log.info("llm.call", model="gemma-4", input_tokens=N, output_tokens=M)`
- temperature=0 for analysis agents, temperature=0.3 for committee members

### Data

- All market data normalized to `StandardOHLCV` before passing to analysis
- KR tickers: `{code}.KS` (KOSPI) or `{code}.KQ` (KOSDAQ)
- US tickers: plain symbol (`AAPL`, `NVDA`)
- Currency always explicit: `KRW` or `USD`. Use `utils/fx.py` for conversion
- API failures → log warning + try fallback source. Never silently skip data

### DB

- Schema in `db/schema.sql`, migrations in `db/migrations/`
- All DB access through `src/ib_invest_agent/db/repository.py` (typed methods)
- `portfolio_state` reads are always read-only
- `portfolio_updater` only runs on explicit user action, never automatically

### Testing

- Unit tests mock external APIs (pykrx, yfinance, DART, FRED)
- Integration tests use SQLite in-memory DB
- Test fixtures in `tests/fixtures/*.json`
- Committee voting tests must cover: unanimous, majority, split scenarios

### Logging

- JSON structured logging via structlog
- Every agent logs `agent.start` and `agent.complete` with duration
- API calls log source, endpoint, status
- LLM calls log model, token counts
- See `config/logging.yaml` for levels and destinations

## File Reference

| Path | Purpose |
|------|---------|
| `ib-invest-agent.plan.md` | Full project plan with API references and agent specs |
| `config/agent_config.yaml` | Agent parameters, light/deep thresholds |
| `config/committee_prompts.yaml` | Bull/Bear/Neutral system prompts |
| `config/compliance_rules.yaml` | Position limits, sector limits |
| `config/markets.yaml` | Default watching markets |
| `db/schema.sql` | Full DB schema |

## Common Tasks

```bash
# Run full analysis
uv run python -m ib_invest_agent.main --scope full

# Run quick scan (light only)
uv run python -m ib_invest_agent.main --scope quick

# Update portfolio after user trade
uv run python -m ib_invest_agent.main update-portfolio \
  --ticker 005930.KS --direction BUY --qty 50 --price 72000

# Run tests
uv run pytest tests/

# Initialize DB
uv run python -m ib_invest_agent.db.migrate

# Check data source health
uv run python -m ib_invest_agent.main data-check
```
