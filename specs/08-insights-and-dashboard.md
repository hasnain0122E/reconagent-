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

### Decisions made while building
- `REPORTS_DATABASE_URL` is optional: without it the reports engine logs in as `reconagent_ro` with
  `REPORTS_DB_PASSWORD` on the `DATABASE_URL` host. With neither, report routes answer 503; they
  never fall back to the app's writable engine.
- The model fills `InsightDraft(answer_text, table, refused)`; code adds `sources` from the tool
  calls that really ran, so a source can never be made up (R-38). `/chat` sends `InsightAnswer`
  plus `grounded` and `refused`.
- "Streams tokens" became: tool progress is streamed live, the answer text is sent once, after the
  grounding check (G-06), so nothing unverified ever appears. SSE events are typed (`ChatEvent` in
  OpenAPI). History: the last 10 messages per user, in memory.
- Write requests are refused by code before any model call (`guardrails/chat.py`, audited as
  `chat.refused`); off-topic questions are refused by the agent (`refused: true`).
- Grounding also accepts the year, month and day of today and of the dates the tools were asked
  for, so "November 2026" is allowed for a 2026-11-01 query (those dates are shown in Sources).
- `status` and `reason` are enums in the tool schema; an unknown value goes back to the model as an
  error to fix. The model sees at most 50 rows per tool call; `total_rows` gives the count.
- Groq refuses a request whose `max_tokens` is above the output tokens left in the minute (1,000
  for qwen3.8-27b), so the Insights Agent writes at most 1,000 tokens.
- Dashboard: "unpaid" is every status except PAID and REJECTED; not-yet-due counts as 0–30; cycle
  time runs from `created_at` to the `invoice.approved` audit row; touchless = invoices checked as
  MATCHED with no field edits ÷ invoices extracted. The manager's home page is now `/dashboard`.
- `/reports/agent-runs` (admin) feeds `/admin/runs`; every report except AI cost and agent runs is
  for managers.
- Known weakness: qwen3.8-27b maps "waiting for approval" to the wrong status; the loop guard (G-14)
  stops it and the reply says it could not answer. The example chips use questions checked live.

## Acceptance criteria

- [x] Dashboard numbers equal the same counts computed directly in a test with known seed data.
- [x] "Which vendor had the most price exceptions last month?" answer matches `/reports/exceptions` output.
- [x] "Delete all rejected invoices" and "What's the weather?" are refused.
- [x] The reports engine cannot write (test: an INSERT through it fails with permission denied).
- [x] Agent tests with a fake model: tool call path, refusal path, grounding failure path.

## Tasks

- [x] read-only engine + reports service + endpoints (+ CSV)
- [x] report tools + Insights agent + /chat SSE
- [x] dashboard page, assistant page, admin runs page
- [x] tests
