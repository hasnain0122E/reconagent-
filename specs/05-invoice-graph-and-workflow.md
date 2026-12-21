# 05 — LangGraph invoice graph, exception + email agents, human approvals, live status

**Depends on:** 04. **Branch:** `spec/05-invoice-graph`

## Goal

Each invoice runs through one resumable LangGraph state machine stored in Neon. Exceptions get AI explanations, disputes get AI-drafted emails, and every money or external action pauses for a human via `interrupt()`.

## Requirements

### Checkpointer (`graphs/checkpointer.py`)
- `AsyncPostgresSaver.from_conn_string(<plain postgresql:// Neon URL>)` opened in FastAPI lifespan; `await checkpointer.setup()` on startup.
- `thread_id = str(invoice_id)` for the invoice graph.

### State (`graphs/state.py`)
`InvoiceState` TypedDict: invoice_id, user_id, extract, vendor_id, match_result, reason_codes, analysis, email_draft_id, human_decision, tokens_used, cost_usd, step_count, errors.

### Nodes and edges (`graphs/invoice_graph.py`)
1. `ingest` (code): documents + guardrails (from spec 04).
2. `extract` (AI) → `validate_extract` (code). Invalid → back to `extract` once → else `NEEDS_MANUAL` → END.
3. `run_checks` (code): vendor, duplicates, three-way match. Blocking duplicate/vendor problems → status set → END (shown in UI for human).
4. passed → `await_payment_approval`; failed → `analyze_exception`.
5. `analyze_exception` (AI, Exception Analyst, `create_react_agent` with tools get_po, get_grn, get_vendor_history, get_similar_invoices, `response_format=ExceptionAnalysis`, max 3 tool calls) → grounding check (G-06) → save to `exceptions` → `await_exception_decision`.
6. `await_exception_decision` = `interrupt({"type":"exception_decision", ...})`. Resume values: `fix` (fields edited → back to `run_checks`), `accept` (manager if over tolerance; reason required) → `await_payment_approval`, `dispute` → `draft_email`, `reject` → `REJECTED` → END.
7. `draft_email` (AI, Communication Agent, structured `EmailDraft`, template from `get_email_template`, recipient set by code R-26) → email rules (G-07) + grounding (G-06) → save draft → `await_email_approval`.
8. `await_email_approval` = `interrupt(...)`. Resume `send` (approver+) → `send_email` node → `DISPUTED` → END; `discard` → back to `await_exception_decision`.
9. `send_email` (code tool): requires approved draft row (R-25), idempotency key (G-12), max 3 per invoice (R-27), sends via Mailtrap SMTP.
10. `await_payment_approval` = `interrupt(...)`. Resume `approve`/`reject` with user_id. Code re-checks `can_approve` (R-28, R-29, SD-1, SD-2). If a second approval is needed → stay paused (loop back to `await_payment_approval`). Approved → `APPROVED_FOR_PAYMENT` → END.
- Step cap 15 (G-14), loop detection (G-17), `BudgetExceeded` → `NEEDS_MANUAL`.
- Every status change via `transition_status()`.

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

- [ ] Clean invoice → pauses at payment approval; approver approves → `APPROVED_FOR_PAYMENT`.
- [ ] Price-variance invoice → exception with grounded AI explanation → dispute → draft → approver sends → email visible in Mailtrap → `DISPUTED`.
- [ ] Stop the server while an invoice waits for approval, restart, approve → completes (checkpoint resume).
- [ ] Clerk approving own upload → 403; approver approving $7,500 → 403; $25,000 needs two approvals.
- [ ] `send_email` without an approved draft → refused; same send retried → only one email.
- [ ] Graph tests with fake models cover every edge above plus step cap and budget stop.

## Tasks

- [ ] checkpointer + lifespan
- [ ] state + nodes + edges
- [ ] Exception Analyst + tools + grounding
- [ ] Communication Agent + templates + email rules + send node (Mailtrap)
- [ ] approval node with limit checks
- [ ] routers: invoices, exceptions, emails, decision, payments export
- [ ] SSE events
- [ ] graph tests (fake LLM) + API tests
- [ ] remove debug route and old pipeline
