# 05 — LangGraph invoice graph, exception + email agents, human approvals, live status

**Depends on:** 04. **Branch:** `spec/05-invoice-graph`

## Goal

Each invoice runs through one resumable LangGraph state machine stored in Neon. Exceptions get AI explanations, disputes get AI-drafted emails, and every money or external action pauses for a human via `interrupt()`.

## Requirements

### Checkpointer (`graphs/checkpointer.py`)
- `AsyncPostgresSaver` on a connection pool over the direct (plain `postgresql://`) Neon URL, opened in FastAPI lifespan; `await checkpointer.setup()` on startup. Its tables live in their own schema, `langgraph`, apart from our migrations.
- `thread_id = str(invoice_id)` for the invoice graph.

### State (`graphs/state.py`)
`InvoiceState` TypedDict: invoice_id, user_id, extract, vendor_id, match_result, reason_codes, analysis, email_draft_id, human_decision, tokens_used, cost_usd, step_count, errors.

### Nodes and edges (`graphs/invoice_graph.py`)
1. `ingest` (code): documents + guardrails (from spec 04).
2. `extract` (AI) → `validate_extract` (code). Invalid → back to `extract` once → else `NEEDS_MANUAL` → END.
3. `run_checks` (code): vendor, duplicates, three-way match. Blocking duplicate/vendor problems → status set → END (shown in UI for human).
4. passed → `await_payment_approval`; failed → `analyze_exception`.
5. `analyze_exception` (AI, Exception Analyst, `langchain.agents.create_agent` (replaces the deprecated `create_react_agent`) with tools get_po, get_grn, get_vendor_history, get_similar_invoices, `response_format=ToolStrategy(ExceptionAnalysis)`, max 3 tool calls; Groq cannot combine tools with structured output, so the answer comes back as a tool call) → grounding check (G-06) → save to `exceptions` → `await_exception_decision`.
6. `await_exception_decision` = `interrupt({"type":"exception_decision", ...})`. Resume values: `fix` (fields edited → `reopen` → `run_checks`), `accept` (manager only; reason required; never for DUPLICATE, UNKNOWN_VENDOR or VENDOR_BLOCKED) → `await_payment_approval`, `dispute` → `draft_email`, `reject` → `REJECTED` → END.
7. `draft_email` (AI, Communication Agent, structured `EmailDraft`, template from `get_email_template`, recipient set by code R-26) → email rules (G-07) + grounding (G-06) → save draft → `await_email_approval`.
8. `await_email_approval` = `interrupt(...)`. Resume `send` (approver+) → `send_email` node → `DISPUTED` → END; `discard` → back to `await_exception_decision`.
9. `send_email` (code tool): requires approved draft row (R-25), idempotency key (G-12), max 3 per invoice (R-27), sends via Mailtrap SMTP.
10. `await_payment_approval` = `interrupt(...)`. Resume `approve`/`reject` with user_id. Code re-checks `can_approve` (R-28, R-29, SD-1, SD-2). If a second approval is needed → stay paused (loop back to `await_payment_approval`). Approved → `APPROVED_FOR_PAYMENT` → END.
- Step cap 15 (G-14), loop detection (G-17), `BudgetExceeded` → `NEEDS_MANUAL`.

### Decisions made while building
- The step cap and the 20,000-token cap count from the last human action, so repeated fixes do not trip them.
- `reject` of an exception or a payment: approver or manager. `dispute`: any staff role. A clerk who checked low-confidence fields confirms them by saving the fields (`PATCH .../fields` with `confirmed_fields`), not by accepting.
- Editing fields of a finished invoice in `NEEDS_MANUAL`, `UNKNOWN_VENDOR`, `ON_HOLD`, `DISPUTED` or a duplicate `EXCEPTION` starts the graph again at `reopen` → `run_checks`.
- The extraction retry is now the graph's `extract` → `validate_extract` loop. Scans are copied to text in `ingest` (spec 04).
- The Exception Analyst gets a fact sheet computed by code (differences, percentages, quantities over receipt), so it never calculates. One `exceptions` row per reason code; `ai_summary` is null when no grounded explanation came back.
- The Communication Agent needs no tools: code fetches the template (`get_email_template`, audited) and saves the draft. A draft that still breaks the email rules after one retry is saved as `blocked`; a person must rewrite it (`PUT /emails/{id}`, same rules) before it can be approved.
- Email status `discarded` added (migration 0005). `max_dispute_emails` (R-27) is a rule setting, default 3.
- If sending fails (SMTP down), the approved draft stays waiting and the approver can press Send again.
- Decisions return 202: the API checks the decision first (409 wrong state, 403 role or limit), then resumes the graph in the background; the node checks again (G-11).
- Every status change via `transition_status()`.
- On startup the API continues runs that a restart stopped between steps (`runtime.recover()`); paused runs keep waiting. A stopped step is repeated, which is safe (G-12).
- An agent may ask for several tools in one answer. They run one at a time, because they share one database session.

### Grounding + email rules (`guardrails/grounding.py`, `guardrails/email_rules.py`)
- Extract numbers (amounts, quantities, percents) from AI text; each must match a value in that run's tool outputs or match_result (normalised, ±0.01). Fail → regenerate once → else mark explanation "unavailable", keep exception for human.
- Email rules: block account numbers/IBANs, phrases promising payment dates, threats, words like "internal"; recipient must equal vendor email.

### API (replace `/debug/match` and `pipeline.process_invoice`)
- `POST /invoices` now starts the graph (background).
- `GET /invoices` (filters: status, vendor, urgent, date range; pagination), `GET /invoices/{id}` (header, lines, match result, exceptions, drafts, approvals, audit trail, `pending_action` from graph state).
- `PATCH /invoices/{id}/fields` (clerk+; sets last_edited_by; resumes with `fix`).
- `POST /invoices/{id}/decision` body `{action, comment?, reason?}` → `Command(resume=...)`; 409 if the graph is not waiting for that action type; 403 by role/limit.
- `GET /exceptions`, `GET /emails?status=draft`, `PUT /emails/{id}` (edit draft), `POST /emails/{id}/approve-send`.
- `GET /payments/export` (manager) CSV of APPROVED_FOR_PAYMENT.
- `GET /invoices/{id}/events` SSE: each node emits `{step, status, message}` via an in-process asyncio queue per invoice (single Render instance is fine for this project).

### Prompts
`agents/prompts/exception_analyst.md`, `communication.md`, plus email templates seeded into `settings` or a `email_templates` table per reason code.

## Acceptance criteria

- [x] Clean invoice → pauses at payment approval; approver approves → `APPROVED_FOR_PAYMENT`.
- [x] Price-variance invoice → exception with grounded AI explanation → dispute → draft → approver sends → email visible in Mailtrap → `DISPUTED`.
- [x] Stop the server while an invoice waits for approval, restart, approve → completes (checkpoint resume).
- [x] Clerk approving own upload → 403; approver approving $7,500 → 403; $25,000 needs two approvals.
- [x] `send_email` without an approved draft → refused; same send retried → only one email.
- [x] Graph tests with fake models cover every edge above plus step cap and budget stop.

## Tasks

- [x] checkpointer + lifespan
- [x] state + nodes + edges
- [x] Exception Analyst + tools + grounding
- [x] Communication Agent + templates + email rules + send node (Mailtrap)
- [x] approval node with limit checks
- [x] routers: invoices, exceptions, emails, decision, payments export
- [x] SSE events
- [x] graph tests (fake LLM) + API tests
- [x] remove debug route and old pipeline
