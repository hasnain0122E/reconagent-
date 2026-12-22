# 08 — Dashboard, reports and the Insights chat agent

**Depends on:** 07. **Branch:** `spec/08-insights-dashboard`

## Goal

Managers see the AP picture at a glance and can ask questions in plain English, answered only from read-only report tools with sources shown.

## Requirements

### Read-only DB access (G-13)
- Second async engine using `REPORTS_DATABASE_URL` (the `reconagent_ro` SELECT-only role).
- All report SQL in `services/reports.py` as fixed SQLAlchemy queries with bound parameters, `LIMIT 500`.

### Report endpoints (manager; admin for cost)
- `GET /reports/dashboard` → counts by status, exceptions by reason (last 30 days), aging buckets 0–30/31–60/61–90/90+ on unpaid invoices by due date, avg cycle time (created → APPROVED_FOR_PAYMENT) in hours, touchless rate (MATCHED with no field edits ÷ all extracted), AI cost this month (R-36).
- `GET /reports/aging`, `/reports/exceptions`, `/reports/vendors`, `/reports/ai-cost` — each also `?format=csv`.

### Report tools for the agent (`tools/report_tools.py`)
`query_invoices(status?, vendor?, date_from?, date_to?)`, `query_exceptions(reason?, vendor?, date_from?, date_to?)`, `aging_report()`, `vendor_stats(vendor?, months=3)`, `cost_report(month?)` — thin wrappers over `services/reports.py`, return compact JSON.

### Insights Agent (`agents/insights.py`)
- `create_agent(model_main, tools=report_tools, response_format=ToolStrategy(InsightAnswer))` (`langchain.agents`; `create_react_agent` is deprecated); `InsightAnswer(answer_text, table: list[dict] | None, sources: list[SourceRef])`.
- Prompt: answer only AP questions from tool data; refuse writes and off-topic (G-04); never invent numbers.
- Grounding check (R-38/G-06) on `answer_text`; fail → reply "I couldn't verify that answer" + the raw table.
- `POST /chat` (manager) streams tokens via SSE, final event carries `InsightAnswer`. Keep last 10 messages per user in memory/DB for context.

### UI
- `/dashboard`: KPI tiles + Recharts (exceptions by reason bar, aging bar, monthly invoice volume line) + "urgent" list.
- `/assistant`: chat UI; each answer shows its table and a "Sources" expander listing tool + arguments; 4 example questions as chips.
- `/admin/runs`: agent_runs table (agent, model, tokens, cost, status, trace link) with filters.

## Acceptance criteria

- [ ] Dashboard numbers equal the same counts computed directly in a test with known seed data.
- [ ] "Which vendor had the most price exceptions last month?" answer matches `/reports/exceptions` output.
- [ ] "Delete all rejected invoices" and "What's the weather?" are refused.
- [ ] The reports engine cannot write (test: an INSERT through it fails with permission denied).
- [ ] Agent tests with a fake model: tool call path, refusal path, grounding failure path.

## Tasks

- [ ] read-only engine + reports service + endpoints (+ CSV)
- [ ] report tools + Insights agent + /chat SSE
- [ ] dashboard page, assistant page, admin runs page
- [ ] tests
