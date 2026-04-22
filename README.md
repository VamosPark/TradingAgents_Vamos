# IB Investment Agent

투자은행(IB)의 리서치-투자 의사결정 프로세스를 multi-agent 아키텍처로 구현한 개인 포트폴리오 분석 시스템.

**핵심 원칙**: 분석만 수행, 직접 매매 없음. DB에서 포트폴리오를 읽고 Buy/Sell/Hold 판정을 리포트로 제공.

---

## Overview

실제 IB 조직의 워크플로우를 그대로 재현한다. 각 에이전트는 실제 IB 역할에 1:1 매핑된다.

```
[포트폴리오 DB]
      │
      ▼
Orchestrator (CIO)
      │
      ├── Light Scan ──────────── 4개 시장 항상 감시
      │   ├── market_data (인덱스)        KOSPI / KOSDAQ / S&P500 / NASDAQ
      │   ├── macro (BOK + FRED)          금리, CPI, 환율
      │   └── alt_data (뉴스/센티먼트)    Fear&Greed, 외국인 동향
      │         │
      │         └── Anomaly Detection ── 이상 신호 종목 발견 → Deep 대상 추가
      │
      └── Deep Analysis ────────── 보유종목 + 이상신호 종목
          ├── market_data (종목별 OHLCV)
          ├── fundamental (DART + SEC EDGAR)
          ├── quant (DCF, multiples, ratio)
          ├── qual (Moat, 경영진, 경쟁우위)  ← LLM
          ├── technical (RSI, MACD, Bollinger)
          ├── sector (피어 비교, 섹터 로테이션)
          ├── sentiment (한/영 뉴스 NLP)     ← LLM
          └── portfolio (포트폴리오 건강도)
                │
                ├── Synthesizer (신호 종합) → CompositeScore
                ├── Valuation (목표가격)
                │
                ├── Committee Bull    ← Gemma 4 (낙관 바이어스)
                ├── Committee Bear    ← Gemma 4 (비관 바이어스)
                ├── Committee Neutral ← Gemma 4 (균형 시각)
                └── Committee Verdict ← 3인 투표 → 최종 판정
                      │
                      ├── Risk Manager (VaR, Stress Test)
                      ├── Compliance (포지션 한도 검증)
                      └── Report Generator → 분석 결과 Markdown 리포트
```

---

## Quick Start

### 1. Prerequisites

- Python 3.12+
- [uv](https://docs.astral.sh/uv/) (package manager)

```bash
# Install uv (if not installed)
pip install uv
```

### 2. Install

```bash
git clone <repo-url>
cd ib-invest-agent

# Install dependencies
uv sync
```

### 3. Configure API Keys

```bash
cp .env.example .env
# .env 파일을 열어 API 키 입력
```

필요한 API 키:

| Key | Source | Required |
|-----|--------|----------|
| `GEMMA_API_KEY` | Google AI Studio | Yes (primary LLM) |
| `DART_API_KEY` | [dart.fss.or.kr](https://dart.fss.or.kr) | Yes (KR fundamentals) |
| `BOK_API_KEY` | [ecos.bok.or.kr](https://ecos.bok.or.kr) | Yes (KR macro) |
| `FRED_API_KEY` | [fred.stlouisfed.org](https://fred.stlouisfed.org) | Yes (US macro) |
| `ALPHA_VANTAGE_API_KEY` | [alphavantage.co](https://www.alphavantage.co) | Recommended |
| `FINNHUB_API_KEY` | [finnhub.io](https://finnhub.io) | Recommended |
| `ANTHROPIC_API_KEY` | Anthropic | Optional (fallback LLM) |

### 4. Initialize Database

```bash
# Create DB schema
uv run python -m ib_invest_agent.db.migrate

# (Optional) Insert sample portfolio for dev/test
uv run python -m ib_invest_agent.db.migrate --seed
```

---

## Usage

### Run Analysis

```bash
# Full analysis: light scan + deep analysis for all holdings + anomalies
uv run python -m ib_invest_agent.main --scope full

# Quick scan: light scan only (market environment briefing, no deep analysis)
uv run python -m ib_invest_agent.main --scope quick
```

**Output**: `reports/YYYY-MM-DD_full_analysis.md` — Markdown 분석 리포트

### Update Portfolio (After a Trade)

에이전트는 매매를 실행하지 않는다. 직접 매매 후 DB에 반영할 때 사용.

```bash
# 삼성전자 50주 72,000원에 매수
uv run python -m ib_invest_agent.main update-portfolio \
  --ticker 005930.KS \
  --direction BUY \
  --qty 50 \
  --price 72000

# AAPL 5주 매도
uv run python -m ib_invest_agent.main update-portfolio \
  --ticker AAPL \
  --direction SELL \
  --qty 5 \
  --price 189.50
```

### Check Data Source Health

```bash
uv run python -m ib_invest_agent.main data-check
```

### Run Tests

```bash
uv run pytest tests/

# With coverage
uv run pytest tests/ --cov=src/ib_invest_agent
```

---

## Project Structure

```
ib-invest-agent/
│
├── CLAUDE.md                    # Claude Code 작업 지침 (에이전트 패턴, 컨벤션)
├── SKILL.md                     # 커스텀 슬래시 커맨드 정의
├── ib-invest-agent.plan.md      # 전체 아키텍처 설계 문서 (상세 스펙)
├── pyproject.toml               # 패키지 설정, 의존성
├── .env.example                 # API 키 템플릿
│
├── src/ib_invest_agent/         # 메인 패키지
│   ├── agents/                  # 에이전트 구현 (Tier별 하위 패키지)
│   │   ├── orchestrator.py      # TIER 0 — CIO (파이프라인 조율)
│   │   ├── data/                # TIER 1 — 데이터 수집
│   │   ├── analysis/            # TIER 2 — 분석 (Deep only)
│   │   ├── synthesis/           # TIER 3 — 신호 종합
│   │   ├── committee/           # TIER 4 — IC 투표 (3-agent)
│   │   ├── risk/                # TIER 5 — 리스크/컴플라이언스
│   │   ├── state/               # TIER 6 — 포트폴리오 상태
│   │   └── reporting/           # TIER 7 — 리포트 생성
│   │
│   ├── models/                  # Pydantic 데이터 모델
│   ├── llm/                     # Gemma 4 클라이언트 + 프롬프트
│   ├── db/                      # DB 연결, 마이그레이션, 레포지토리
│   └── utils/                   # 로거, FX 변환, 정규화
│
├── config/                      # YAML 설정 파일
│   ├── markets.yaml             # 감시 시장 목록
│   ├── agent_config.yaml        # 분석 가중치, 임계값
│   ├── committee_prompts.yaml   # Bull/Bear/Neutral 시스템 프롬프트
│   ├── compliance_rules.yaml    # 포지션 한도
│   └── logging.yaml             # 로그 레벨, 저장 경로
│
├── db/                          # SQL 파일
│   ├── schema.sql               # 전체 스키마
│   ├── migrations/              # 버전별 마이그레이션
│   └── seeds/                   # 개발용 샘플 데이터
│
├── logs/                        # 런타임 로그 (git ignored)
├── reports/                     # 생성된 분석 리포트 (git ignored)
└── tests/
    ├── unit/                    # 단위 테스트 (API mock)
    ├── integration/             # 통합 테스트 (in-memory DB)
    └── fixtures/                # 테스트용 JSON 데이터
```

---

## Code Explanation

### Agent Pattern

모든 에이전트는 동일한 인터페이스를 따른다.

```python
# 모든 에이전트의 구조
async def run(input: SomeInputModel, context: RunContext) -> SomeOutputModel:
    log.info("agent.start", agent=__name__, ...)
    # ... 구현
    log.info("agent.complete", agent=__name__, duration_ms=elapsed)
    return result
```

- **Stateless**: 상태는 input/output 객체로만 흐른다. 에이전트 간 직접 import 없음.
- **RunContext**: run_id, user_id, DB 연결, LLM 클라이언트를 담는 공유 컨텍스트. Orchestrator가 생성해서 하위 에이전트에 전달.
- **Pydantic 모델**: 에이전트 간 데이터 전달은 모두 타입이 지정된 모델로 처리. `models/` 패키지 참고.

### Two-Depth Analysis

```
Light Scan  ───  4개 시장 인덱스 수준 데이터 (빠름, 항상 실행)
                  └── 이상 신호 감지 → Deep 대상 추가
Deep Analysis ── 종목별 상세 분석 (느림, 보유종목 + anomaly만)
```

Light scan에서 감지된 이상 신호 종목(거래량 급등, 갭업/다운 등)은 포트폴리오에 없어도 Deep analysis 대상에 자동 추가되어 신규 편입 후보로 검토된다.

### Investment Committee (3-Agent Voting)

```
동일한 Synthesizer 출력 데이터
        │
        ├── Bull Agent   (낙관: 긍정 신호 1.7x 가중)  ← Gemma 4, temperature=0.3
        ├── Bear Agent   (비관: 부정 신호 1.7x 가중)  ← Gemma 4, temperature=0.3
        └── Neutral Agent (균형: 모든 신호 1.0x)       ← Gemma 4, temperature=0.3
                │
                └── Verdict: 3인 투표 집계
                      3-0 → HIGH confidence
                      2-1 → MEDIUM confidence + 소수의견 기록
                      1-1-1 → HOLD + "추가 분석 필요"
```

각 위원의 바이어스와 프롬프트는 `config/committee_prompts.yaml`에서 관리.

### LLM Integration (Gemma 4)

```python
# src/ib_invest_agent/llm/client.py
response = chat(
    prompt=analysis_data,
    system=build_committee_system_prompt("bull"),
    model="gemma-4",
    temperature=0.3,
    json_mode=True,          # 구조화된 JSON 출력
    agent_name="committee.bull",
)
```

Gemma 4 장애 시 Claude API로 자동 폴백. 모든 LLM 호출은 토큰 수와 소요 시간을 `logs/llm_traces.log`에 기록.

### Data Models

```python
# models/market.py — 시장 데이터
StandardOHLCV      # 표준화된 KR/US 주가 데이터
MarketEnvironment  # Light scan 결과 전체
Anomaly            # 이상 신호 종목

# models/portfolio.py — 포트폴리오
Holding            # 개별 보유 종목
Portfolio          # 전체 포트폴리오 스냅샷
TradeRecord        # 매매 기록

# models/committee.py — 위원회
CommitteeVote      # 개별 위원 투표
CommitteeVerdict   # 최종 판정

# models/analysis.py — 분석 결과
CompositeScore     # Tier 2 점수 집계
AnalysisResult     # 종목별 분석 결과 요약
```

### Database Schema

6개 테이블, SQLite(MVP) / PostgreSQL 호환.

```
users
  └── user_portfolio    (보유 종목, PRIMARY KEY: user_id + ticker)
  └── user_cash         (KRW/USD 현금 잔고)
  └── trade_history     (매매 이력, audit trail — 변경 전/후 스냅샷 보관)
  └── analysis_runs     (분석 실행 단위, run_id = UUID)
        └── analysis_results  (종목별 점수, 투표 결과, 추천 액션)
        └── analysis_reports  (생성된 Markdown 리포트)

market_data_cache         (API 호출 감소용 캐시)
```

`trade_history`는 audit trail 역할 — `portfolio_before` / `portfolio_after` JSON 스냅샷을 항상 기록해 변경 사항을 추적한다.

### Configuration

모든 튜닝 가능한 파라미터는 코드 밖 YAML로 관리한다.

| 파일 | 용도 |
|------|------|
| `config/markets.yaml` | 감시 시장 목록 (인덱스 티커, 시간대) |
| `config/agent_config.yaml` | 분석 가중치, 이상 신호 임계값, VaR 설정 |
| `config/committee_prompts.yaml` | Bull/Bear/Neutral 시스템 프롬프트와 바이어스 가중치 |
| `config/compliance_rules.yaml` | 단일 종목 최대 비중(15%), 섹터 한도(35%), 현금 최소 비율(5%) |
| `config/logging.yaml` | 로그 레벨, 파일 경로, 보관 기간 |

---

## Logging

JSON 구조화 로그 (`structlog`). 모든 이벤트는 `run_id`로 추적 가능.

```json
{"timestamp": "2026-04-07T09:30:00+09:00", "level": "info",
 "event": "vote.cast", "agent": "committee.bull", "tier": 4,
 "run_id": "abc-123", "ticker": "AAPL", "verdict": "BUY", "confidence": 0.82}
```

| 파일 | 내용 | 보관 |
|------|------|------|
| `logs/agent.log` | INFO+ 전체 이벤트 | 30일 |
| `logs/api_calls.log` | API 호출/실패/폴백 | 14일 |
| `logs/llm_traces.log` | LLM 프롬프트/응답/토큰 수 | 7일 |

---

## Analysis Report Format

`reports/` 디렉토리에 Markdown으로 저장된다.

```markdown
# 투자 분석 리포트 — 2026-04-07

## 1. 시장 환경 (Light Scan)
KOSPI -0.8% | KOSDAQ -1.2% | S&P500 +0.3% | NASDAQ +0.5%
USD/KRW 1,380 | 한국 기준금리 3.25% | Fed 4.50%

## 2. 포트폴리오 현황
총 자산 ₩50,000,000 | 현금 비율 15% | KR 60% / US 40%

## 3. 종목별 분석 결과
### 삼성전자 (005930.KS)
위원회 판정: BUY (2-1, Bull+Neutral 찬성)
Quant: DCF 기준 ₩85,000 (현재가 대비 +24%)
Technical: RSI 45 (중립), 200일선 위 복귀
소수의견 (Bear): 중국 리스크, DRAM 가격 불확실성

## 4. 신규 편입 후보 (Anomaly)
## 5. 추천 액션
## 6. 리스크 요약
## 7. 위원회 회의록
```

---

## Implementation Status

| Phase | Status | Scope |
|-------|--------|-------|
| Phase 1 — MVP | **In Progress** | DB, portfolio state, market data, committee, report |
| Phase 2 — Full Analysis | Planned | DART/SEC, qual analysis, technical, sentiment, sector |
| Phase 3 — Risk | Planned | VaR, stress test, compliance, FX |
| Phase 4 — Production | Planned | 스케줄링, 알림, PDF 리포트 |

Phase 1 구현 우선순위: `db/schema.sql` → `state/reader.py` → `data/market_data.py` → `committee/` → `reporting/generator.py`

---

## Contributing / Development

```bash
# Format & lint
uv run ruff check src/ --fix
uv run ruff format src/

# Run tests
uv run pytest tests/unit/         # fast, no external calls
uv run pytest tests/integration/  # requires DB

# Add a dependency
uv add <package>
```

### Adding a New Agent

1. `src/ib_invest_agent/agents/{tier}/your_agent.py` 생성
2. `async def run(input: YourInput, context: RunContext) -> YourOutput` 구현
3. 필요한 Pydantic 모델을 `models/`에 추가
4. Orchestrator에서 호출 연결
5. `tests/unit/test_your_agent.py` 작성 (외부 API mock 사용)

---

## Reference

- [`ib-invest-agent.plan.md`](./ib-invest-agent.plan.md) — 전체 아키텍처, API 목록, 에이전트 스펙 상세
- [`CLAUDE.md`](./CLAUDE.md) — Claude Code 작업 지침, 코딩 컨벤션
- [`SKILL.md`](./SKILL.md) — 커스텀 슬래시 커맨드 (`/fix`, `/review`, `/security` 등)
