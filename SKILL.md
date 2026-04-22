# Skills — IB Investment Agent

Custom slash commands for Claude Code. Reference with `/skill-name` in Claude Code.

---

## /fix

**Trigger**: Error message or traceback encountered

```
Fix the error.

1. Identify the root cause — don't just suppress the symptom.
2. Search the codebase for related patterns to understand context.
3. Apply the minimal fix. Don't refactor surrounding code.
4. If the fix changes agent input/output contracts, update the Pydantic model.
5. Run `uv run pytest tests/` to verify the fix doesn't break other tests.
6. Report: what broke, why, what changed.
```

---

## /review

**Trigger**: Before commit or PR

```
Code review.

Review the changed files for:
1. Correctness — Does the logic match the agent's IB role? (e.g., bull.py should bias positive)
2. Agent contract — Does run() accept the right input model and return the right output model?
3. Data flow — Is market data normalized to StandardOHLCV? Are KR/US code paths both handled?
4. LLM usage — Are prompts loaded from YAML? Is token usage logged? Is structured output used?
5. Error handling — API failures logged + fallback attempted? No silent data drops?
6. Logging — agent.start/complete events present? Duration tracked?
7. DB — Read-only for portfolio_state? Audit trail for portfolio_updater?
8. Security — No API keys in code? No SQL injection? .env not committed?

Provide feedback as a numbered list.
Severity: MUST-FIX / SHOULD-FIX / NIT
```

---

## /security

**Trigger**: Periodic audit or before deploy

```
Detect potential security risks or vulnerabilities.

Scan the codebase for:
1. Secrets — API keys, tokens, passwords in code or committed files. Check .env, config/, hardcoded strings.
2. SQL injection — Any raw string formatting in SQL queries? All queries must use parameterized statements.
3. Input validation — User inputs (ticker, qty, price) validated before DB write? Pydantic models enforced?
4. Dependency vulnerabilities — Run `uv run pip audit` or check known CVEs in dependencies.
5. Data exposure — Portfolio/trade data must not appear at INFO+ log level in production.
6. API key handling — Keys loaded from env vars, not hardcoded. .env in .gitignore.
7. LLM prompt injection — User-provided ticker names or notes sanitized before LLM prompt insertion.
8. File path traversal — Report generation writes to reports/ — ensure no path manipulation possible.

Report findings with severity: CRITICAL / HIGH / MEDIUM / LOW.
```

---

## /agent-test

**Trigger**: Testing a single agent during development

```
Test a single agent in isolation.

Usage: /agent-test <tier.agent> [ticker]
Example: /agent-test committee.bull AAPL

1. Load test fixture from tests/fixtures/ matching the agent's input model.
2. If no fixture exists, generate minimal sample data.
3. Execute async run() with a mock RunContext (in-memory DB, mock LLM).
4. Validate output matches the expected Pydantic model.
5. Print: input summary → output summary → duration → token usage (if LLM agent).
```

---

## /pipeline

**Trigger**: Debug or full pipeline verification

```
Trace the full Tier 0-7 pipeline for debugging.

1. Set log level to DEBUG for this run.
2. Execute orchestrator, printing transitions at each tier boundary.
3. After completion, summarize:
   - Which agents ran and in what order
   - Duration per tier
   - Total LLM token usage
   - Final committee verdicts per ticker
4. Flag any warnings or errors encountered.
5. Output the generated report path.
```

---

## /prompt-tune

**Trigger**: Committee outputs are too similar or too extreme

```
Review and improve committee system prompts.

1. Read config/committee_prompts.yaml and the latest committee outputs from logs.
2. Check if bull/bear/neutral prompts produce sufficiently differentiated opinions.
3. Verify bias weights are reflected in actual reasoning (bull should cite more positives).
4. Suggest prompt adjustments if outputs are too similar or too extreme.
5. Test changes on 2-3 sample tickers and compare before/after.
6. Update the YAML only if improvements are confirmed. Log the change reason.
```

---

## /data-check

**Trigger**: Daily health check or on data failure

```
Check API connectivity and data freshness.

Test all configured data sources:
- KR: pykrx (KOSPI index), DART API (ping), BOK API (latest rate)
- US: yfinance (S&P500), Alpha Vantage (quota check), FRED (latest fed rate)
- News: NewsAPI (headline test), Finnhub (status)

For each source, report:
- Status: OK / FAIL / DEGRADED
- Latency (ms)
- Remaining daily quota
- Last data date

Flag any source returning stale data (>1 business day old).
Print results as a table.
```

---

## /schema

**Trigger**: DB schema changes or fresh setup

```
Check or migrate DB schema.

1. Compare current DB schema against db/schema.sql.
2. List pending migrations in db/migrations/.
3. --apply flag: run pending migrations in order.
4. --seed flag: insert sample data from db/seeds/.
5. Print current table list with row counts.
```

---

## /report

**Trigger**: After analysis run, or to regenerate

```
Show or regenerate the latest analysis report.

1. Find the latest report in reports/ or analysis_reports DB table.
2. --regen flag: re-run report_generator with latest analysis_run data.
3. Display: executive summary, per-ticker verdicts, key risks, vote results.
4. If no report exists, suggest running /pipeline first.
```

---

## /cost

**Trigger**: Periodic token usage review

```
Track Gemma 4 token usage and estimated cost.

1. Query analysis_runs for recent runs (default: last 30 days).
2. Sum total_tokens per run, break down by agent (from logs/llm_traces.log).
3. Estimate cost based on current Gemma 4 pricing.
4. Show: per-run cost, per-agent cost breakdown, 30-day trend.
5. Flag any agent consuming disproportionate tokens (>30% of total).
```

---

---

## /suggest

**Trigger**: You have an idea, opinion, or architectural change to propose

```
Apply the user's suggestion to the codebase or plan.

1. Read the suggestion carefully.
2. Search affected files to understand the current implementation.
3. Assess feasibility: does it conflict with existing architecture or conventions?
4. If valid: propose and apply the minimal change (code, config, or schema).
5. If there is a trade-off: list pros/cons clearly and ask for confirmation before applying.
6. After applying: update CLAUDE.md if the suggestion changes a project convention.
7. If the suggestion affects the DB schema, create a new migration file.
```

---

## Summary

| Skill | When to use |
|-------|------------|
| `/fix` | Error encountered |
| `/review` | Before commit/PR |
| `/security` | Periodic / before deploy |
| `/agent-test` | Testing single agent |
| `/pipeline` | Debug full T0-T7 flow |
| `/prompt-tune` | Committee prompt tuning |
| `/data-check` | API health verification |
| `/schema` | DB migration / setup |
| `/report` | View / regenerate report |
| `/cost` | LLM token cost tracking |
| `/suggest` | Propose idea or architecture change |
